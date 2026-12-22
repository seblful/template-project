"""Tests for building the application."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from demo_proj.app import create_app, create_serving_app
from demo_proj.logging import get_logger


def test_operations_are_named_after_their_route_functions() -> None:
    """A generated client gets `read_health`, not `read_health_api_health_get`."""
    operation = create_app().openapi()["paths"]["/api/health"]["get"]

    assert operation["operationId"] == "read_health"


def test_operation_names_are_unique() -> None:
    """No two routes share a function name: a generated client could not have both."""
    paths = create_app().openapi()["paths"].values()
    names = [operation["operationId"] for path in paths for operation in path.values()]

    assert sorted(names) == sorted(set(names))


def test_serving_app_configures_logging_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The app uvicorn builds logs in the format the environment selects."""
    monkeypatch.setenv("DEMO_PROJ_LOGGING__FORMAT", "json")

    assert isinstance(create_serving_app(), FastAPI)

    get_logger("test").info("serving")
    assert json.loads(capsys.readouterr().err)["event"] == "serving"


def test_a_built_web_app_is_served_beside_the_api(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Every page is the web app's index.html, while `/api` stays the API's."""
    (tmp_path / "index.html").write_text("the web app", encoding="utf-8")
    monkeypatch.setenv("DEMO_PROJ_WEB_DIST", str(tmp_path))
    client = TestClient(create_serving_app())
    browser = {"Accept": "text/html"}

    assert client.get("/", headers=browser).text == "the web app"
    assert client.get("/some/page", headers=browser).text == "the web app"
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/missing").status_code == 404


def test_an_empty_web_dist_serves_no_files(monkeypatch: pytest.MonkeyPatch) -> None:
    """A variable left empty is unset, not the working directory with its `.env`."""
    monkeypatch.setenv("DEMO_PROJ_WEB_DIST", "")

    response = TestClient(create_serving_app()).get("/pyproject.toml")

    assert response.status_code == 404
