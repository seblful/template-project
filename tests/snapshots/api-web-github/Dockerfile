# The API and the web app it serves, in one image:
#   docker build --tag demo-proj .
#   docker run --rm --publish 8000:8000 demo-proj

# The version web/package.json names, so the lockfile is read by the Bun that wrote it.
FROM oven/bun:1.4.5-slim AS web
WORKDIR /web
COPY web/package.json web/bun.lock ./
RUN bun install --frozen-lockfile
COPY web ./
RUN bun run build

FROM python:3.14-slim-trixie AS build
# The line pyproject.toml caps uv_build to.
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
# No download: the last stage has this same Python, but not one that uv installed.
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first, in a layer that only a changed lockfile rebuilds.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-editable

FROM python:3.14-slim-trixie
RUN useradd --system --no-create-home app
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY --from=web /web/dist ./web/dist
ENV PATH="/app/.venv/bin:$PATH" \
    DEMO_PROJ_LOGGING__FORMAT=json \
    DEMO_PROJ_WEB_DIST=/app/web/dist
USER app
EXPOSE 8000
# Python, because the slim image has no curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"]
CMD ["demo-proj", "serve", "--host", "0.0.0.0"]
