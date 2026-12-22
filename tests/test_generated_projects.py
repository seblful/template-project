"""Generate each answer set with its tasks and hold it to the checks it defines.

Slow: this needs uv, Bun and network access, and installs a project per answer set.
Template sources are not valid Python until rendered, so this is the only real test of
them. Run one set with `uv run pytest -m slow -k cli-none-py311`.
"""

import json
import re
import subprocess
import urllib.request
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml
from support import (
    ANSWER_SETS,
    BASE_ANSWERS,
    PACKAGE,
    REPO,
    Project,
    generate,
    run,
    run_every_check,
)

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module", params=list(ANSWER_SETS))
def project(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Project:
    """Generate one project per answer set, shared by every test that checks it."""
    answers = {**BASE_ANSWERS, **ANSWER_SETS[request.param]}
    path = tmp_path_factory.mktemp(request.param) / "demo-proj"
    generate(path, answers)
    return Project(request.param, path, answers)


def test_every_check_passes(project: Project) -> None:
    """The project passes every check it defines, and its git hooks are installed.

    The ruff-format and mdformat hooks carry the most weight: the template runs no
    formatter, so they see exactly what the template sources render to.
    """
    hooks = project.path / ".git" / "hooks"
    assert (hooks / "pre-commit").is_file()
    assert (hooks / "pre-push").is_file()
    assert (hooks / "commit-msg").is_file()

    run_every_check(
        project.path,
        web=project.answers.get("web", False),
        github=project.answers["ci"] == "github",
    )


def test_commit_message_hook_enforces_conventional_commits(project: Project) -> None:
    """The commit-msg hook rejects a free-form subject, accepts a conventional one."""

    def commit(message: str) -> subprocess.CompletedProcess[str]:
        """Make an empty commit with `message`, the hooks enabled."""
        identity = ("-c", "user.name=Demo Author", "-c", "user.email=demo@example.com")
        return subprocess.run(
            ["git", *identity, "commit", "--allow-empty", "-m", message],
            cwd=project.path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )

    rejected = commit("updated some stuff")
    assert rejected.returncode != 0, rejected.stdout + rejected.stderr
    accepted = commit("chore: check the commit-msg hook")
    assert accepted.returncode == 0, accepted.stdout + accepted.stderr


def _fails_with(
    project: Project, planted: Mapping[str, str], command: list[str], rule: str
) -> None:
    """Assert `command` fails naming `rule` while `planted` files are in place.

    Every planted file is restored or removed afterwards, so the project stays as
    generated for the other tests that share it.
    """
    originals = {}
    for name, content in planted.items():
        path = project.path / name
        originals[path] = path.read_bytes() if path.exists() else None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    try:
        result = subprocess.run(
            command,
            cwd=project.path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    finally:
        for path, original in originals.items():
            if original is None:
                path.unlink()
            else:
                path.write_bytes(original)
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert rule in output, output


def test_import_linter_rejects_a_cycle(project: Project) -> None:
    """The import-linter hook fails on two modules that import each other."""
    _fails_with(
        project,
        {
            f"src/{PACKAGE}/ping.py": f"import {PACKAGE}.pong\n",
            f"src/{PACKAGE}/pong.py": f"import {PACKAGE}.ping\n",
        },
        ["uv", "run", "lint-imports", "--no-logo"],
        "Modules do not import each other in a cycle BROKEN",
    )


def test_import_linter_keeps_services_free_of_http(project: Project) -> None:
    """In an API, a service that imports FastAPI fails the import-linter hook."""
    if project.answers["project_type"] != "api":
        pytest.skip("only an API has services")
    service = f"src/{PACKAGE}/health/service.py"
    original = (project.path / service).read_text(encoding="utf-8")
    _fails_with(
        project,
        {service: original + "\nimport fastapi\n"},
        ["uv", "run", "lint-imports", "--no-logo"],
        "Services and schemas know nothing of HTTP BROKEN",
    )


def test_biome_rejects_what_the_guidelines_forbid(project: Project) -> None:
    """The web app's Biome check fails on import cycles, ui/ using a feature and `any`.

    Biome only warns about `any` and `!`, so the check has to fail on warnings.
    """
    if not project.answers.get("web", False):
        pytest.skip("no web app in this answer set")
    biome = ["bun", "run", "--cwd", "web", "check"]
    _fails_with(
        project,
        {
            "web/src/lib/ping.ts": (
                'import { pong } from "./pong";\n\nexport const ping = () => pong;\n'
            ),
            "web/src/lib/pong.ts": (
                'import { ping } from "./ping";\n\nexport const pong = () => ping;\n'
            ),
        },
        biome,
        "noImportCycles",
    )
    _fails_with(
        project,
        {
            "web/src/ui/Probe.ts": (
                'import { healthQuery } from "../features/health/queries";\n\n'
                "export const probe = healthQuery;\n"
            ),
        },
        biome,
        "noRestrictedImports",
    )
    _fails_with(
        project,
        {
            "web/src/lib/probe.ts": (
                "export function probe(value: any) {\n  return value.name;\n}\n"
            ),
        },
        biome,
        "noExplicitAny",
    )
    _fails_with(
        project,
        {
            "web/src/lib/probe.ts": (
                "export function probe(items: string[]) {\n  return items[0]!;\n}\n"
            ),
        },
        biome,
        "noNonNullAssertion",
    )


def test_gitlab_pins_the_checksum_of_the_bun_it_downloads(project: Project) -> None:
    """The checksum in GitLab's CI is that of the version web/package.json names.

    The two are separate files, so a bump of one alone would first fail in a user's
    pipeline: no test here runs GitLab's CI.
    """
    if not project.answers.get("web", False) or project.answers["ci"] != "gitlab":
        pytest.skip("GitLab installs Bun only for a web app")
    package = json.loads((project.path / "web/package.json").read_text("utf-8"))
    tag = package["packageManager"].replace("bun@", "bun-v")
    ci = yaml.safe_load((project.path / ".gitlab-ci.yml").read_text("utf-8"))
    checksum = ci[".bun"]["variables"]["BUN_SHA256"]

    releases = "https://github.com/oven-sh/bun/releases/download"
    with urllib.request.urlopen(f"{releases}/{tag}/SHASUMS256.txt", timeout=30) as page:
        listed = page.read().decode().splitlines()

    assert f"{checksum}  bun-linux-x64.zip" in listed


def test_package_name_cannot_be_a_name_python_uses(project: Project) -> None:
    """The validator lists every keyword and standard library module of this Python.

    Checked here because the project's Python is the one that matters, and the newest
    answer set is the first to meet a new module.
    """
    if project.answers["python_version"] in {"3.11", "3.12"}:
        pytest.skip("has modules that are gone since, whose names are free")
    script = "import keyword, sys; print(*keyword.kwlist, *sys.stdlib_module_names)"
    names = run("uv", "run", "python", "-c", script, cwd=project.path).stdout.split()
    config = yaml.safe_load((REPO / "copier.yml").read_text(encoding="utf-8"))
    listed = set(config["package_name"]["validator"].split())

    # Other names, such as `_thread` or `True`, are not valid answers to begin with.
    taken = {name for name in names if re.fullmatch("[a-z][a-z0-9_]*", name)}
    assert taken - listed == set()


def test_a_version_bump_refreshes_the_api_client(project: Project) -> None:
    """Committing only a new version runs the client hook, whose output contains it.

    Skipped there, the stale client would first fail in CI, which runs every hook.
    """
    if not project.answers.get("web", False):
        pytest.skip("no web app in this answer set")
    try:
        run("uv", "version", "--bump", "patch", cwd=project.path)
        run("git", "add", "--all", cwd=project.path)
        result = subprocess.run(
            ["uv", "run", "prek", "run", "api-client"],
            cwd=project.path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    finally:
        run("git", "restore", "--staged", "--worktree", ".", cwd=project.path)
    output = result.stdout + result.stderr
    assert result.returncode != 0, output
    assert "files were modified by this hook" in output, output


def test_copy_into_an_existing_repo_commits_nothing(tmp_path: Path) -> None:
    """Copied over a repo that has commits, the template leaves committing to its owner.

    The first-commit task stages everything, which there would include whatever the
    owner had not committed yet.
    """
    path = tmp_path / "demo-proj"
    path.mkdir()
    identity = ("-c", "user.name=Demo Author", "-c", "user.email=demo@example.com")
    run("git", "init", "--quiet", cwd=path)
    run("git", *identity, "commit", "--allow-empty", "-m", "chore: theirs", cwd=path)
    (path / "notes.txt").write_text("uncommitted work\n", encoding="utf-8")

    generate(path, {**BASE_ANSWERS, "project_type": "library"})

    log = run("git", "log", "--format=%s", cwd=path).stdout.splitlines()
    assert log == ["chore: theirs"]
    status = run("git", "status", "--porcelain", cwd=path).stdout
    assert "?? notes.txt" in status
    assert "?? pyproject.toml" in status


def test_installed_wheel_works(project: Project, tmp_path: Path) -> None:
    """The built wheel imports and runs from an empty directory, and writes nothing.

    Packaging only: settings behavior is the generated test suite's job. Running
    outside the checkout keeps the import from falling back to the source tree.
    """
    project_type = project.answers["project_type"]
    dist = tmp_path / "dist"
    run("uv", "build", "--wheel", "--out-dir", str(dist), cwd=project.path)
    wheel = next(dist.glob("*.whl"))
    smoke = tmp_path / "smoke"
    smoke.mkdir()

    def run_installed(*args: str) -> str:
        """Run a command with only the wheel installed, from the empty directory."""
        python = project.answers["python_version"]
        return run(
            *("uv", "run", "--no-project", "--isolated", "--python", python),
            *("--with", str(wheel), *args),
            cwd=smoke,
        ).stdout

    version = run_installed(
        "python", "-c", f"import {PACKAGE}; print({PACKAGE}.__version__)"
    )
    assert version.strip() == "0.1.0"
    if project_type != "library":
        assert "demo-proj 0.1.0" in run_installed("demo-proj", "--version")
    if project_type == "cli":
        run_installed("demo-proj", "settings")
    if project_type == "api":
        assert '"/api/health"' in run_installed("demo-proj", "openapi")

    assert list(smoke.iterdir()) == []
