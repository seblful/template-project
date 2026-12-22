"""The FastAPI application."""

from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute

from demo_proj import PROJECT_NAME, __version__
from demo_proj.health.router import router as health_router
from demo_proj.logging import setup_logging
from demo_proj.settings import Settings


def _operation_id(route: APIRoute) -> str:
    """Name each operation after its route function.

    A generated API client names its functions after these. FastAPI's default adds
    the path and method, so `read_health` would become `read_health_api_health_get`.
    """
    return route.name


def create_app(*, web_dist: Path | None = None) -> FastAPI:
    """Build the application, with every route under `/api`.

    A factory rather than a module-level app, so each test and each CLI command gets
    a fresh instance instead of sharing state through an import.

    Args:
        web_dist: Folder of a built web app to serve at `/`; None serves the API alone.
    """
    api = APIRouter(prefix="/api")
    api.include_router(health_router)
    # The interactive docs move under /api too: a frontend served from the same
    # origin owns every other path, /docs included.
    app = FastAPI(
        title=PROJECT_NAME,
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        generate_unique_id_function=_operation_id,
    )
    app.include_router(api)
    if web_dist is not None:
        # The app's own router owns its pages, so each of them is index.html. Only a
        # request for HTML gets it: a missing asset or a mistyped API call is a 404.
        app.frontend("/", directory=web_dist, fallback="index.html")
    return app


def create_serving_app() -> FastAPI:
    """Configure logging from the environment, then build the application.

    This is what uvicorn calls, in the process that serves. With reload that is a
    fresh child process, which inherits the environment but not the parent's logging
    setup, so it is redone here.
    """
    settings = Settings()
    setup_logging(settings.logging)
    return create_app(web_dist=settings.web_dist)
