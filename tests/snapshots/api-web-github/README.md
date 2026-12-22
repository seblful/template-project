# demo-proj

A generated demo project.

## Setup

Needs [uv](https://docs.astral.sh/uv/), which brings its own Python 3.14, and [Bun](https://bun.sh/) for the web app.

```bash
uv sync
bun install --cwd web
```

## Usage

```bash
uv run demo-proj serve            # interactive docs at http://127.0.0.1:8000/api/docs
uv run demo-proj serve --reload   # restarts on source changes, for development
uv run demo-proj openapi          # the OpenAPI schema, as JSON
```

Every route lives under `/api`, which leaves the other paths free for a web app on the same origin: `DEMO_PROJ_WEB_DIST` names the folder of a built one to serve there. `health/` is the example feature; `AGENTS.md` describes the layout every feature follows.

The web app lives in `web/`, a self-contained [Bun](https://bun.sh/) project built with React, [TanStack Router](https://tanstack.com/router), [TanStack Query](https://tanstack.com/query), [Tailwind CSS](https://tailwindcss.com/) and [Vite](https://vite.dev/):

```bash
bun run --cwd web dev     # http://localhost:5173, reloads as you edit
bun run --cwd web build   # static files in web/dist
```

In development, run `serve --reload` and the dev server side by side: the dev server forwards `/api` to the API on port 8000, so both share one origin. They do in production too, where the API serves the built app: the image below does, and so does `DEMO_PROJ_WEB_DIST=web/dist uv run demo-proj serve` after a build.

`web/src/api/` holds a typed client generated from the API's OpenAPI schema, so a renamed field in a Pydantic model breaks the type check of every component that reads it. A hook regenerates it whenever `src/`, the version or a dependency changes; commit what it writes. `AGENTS.md` describes how the app is laid out.

## Configuration

Settings come from environment variables such as `DEMO_PROJ_LOGGING__FORMAT=json`, where the upper-cased package name prefixes every variable and `__` separates a group from its field. The application reads no dotenv file itself; uv loads one into the environment when you select it:

```bash
cp .env.example .env   # local overrides, gitignored
uv run --env-file .env demo-proj serve
```

Set `UV_ENV_FILE=.env` to select it for every `uv run`. Variables already set in the shell win over the file. A missing file, or a misspelled key inside a group, fails at startup.

To add a setting, add a field to a group in `src/demo_proj/settings.py` (use `SecretStr` for secrets) and list it in `.env.example`. A test checks that they match. To read a TOML file as well, override `settings_customise_sources` on `Settings`, as the [pydantic-settings documentation](https://docs.pydantic.dev/latest/concepts/pydantic_settings/#customise-settings-sources) shows.

## Logging

Logs go to stderr as text, or as JSON with `DEMO_PROJ_LOGGING__FORMAT=json`, uvicorn's access and error logs included. `DEMO_PROJ_LOGGING__LEVEL` sets the lowest level that is logged, in any letter case. Python warnings are logged too.

## Container

```bash
docker build --tag demo-proj .
docker run --rm --publish 8000:8000 demo-proj
```

The image serves the API and the built web app on port 8000 as an unprivileged user, and logs JSON. Pass settings with `--env` or `--env-file .env`.

## Development

```bash
uv run prek run --all-files --hook-stage manual   # every check, as CI runs it
```

Commits run lint, import rules, formatting and types, and check that the message is a [Conventional Commit](https://www.conventionalcommits.org/); pushes run the tests and the production build.

## License

MIT, see the `LICENSE` file.
