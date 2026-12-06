# syntax=docker/dockerfile:1
#
# One image for the API and the worker; the command chooses which one runs:
#   API (default): uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-server-header
#   worker:        python -m app.worker
#   release step:  sh -c "alembic upgrade head && python scripts/apply_queue_schema.py"
#
# Targets: `runtime` (default, production) and `dev` (adds the dev tools, for docker compose).
# No secrets or .env files go into the image: settings come from environment variables.

ARG PYTHON_IMAGE=python:3.12-slim

# ---------- builder: resolve the locked dependencies into /app/.venv ----------
FROM ${PYTHON_IMAGE} AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PYTHON=/usr/local/bin/python3
WORKDIR /app

# Dependencies first, in their own layer: a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src ./src
# The app itself, installed into the venv (non-editable, with its prompt and TOML files).
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# ---------- dev-builder: the same plus the dev group, app installed editable from /app/src ----------
FROM builder AS dev-builder
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked

# ---------- runtime: small final image ----------
FROM ${PYTHON_IMAGE} AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --no-create-home app
WORKDIR /app
EXPOSE 8000
# The worker has no HTTP server: compose disables this check for it.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

FROM base AS dev
COPY --from=dev-builder --chown=app:app /app /app
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app alembic ./alembic
COPY --chown=app:app scripts ./scripts
COPY --chown=app:app tests ./tests
COPY --chown=app:app eval ./eval
# ruff, mypy and pytest write their caches into /app (compose keeps .cache in a volume).
RUN mkdir /app/.cache && chown app:app /app /app/.cache
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]

FROM base AS runtime
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app alembic ./alembic
COPY --chown=app:app scripts/apply_queue_schema.py ./scripts/
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
