# syntax=docker/dockerfile:1

# dispatchlab REST API. Build with `docker build -t dispatchlab .` and run with
# `docker run -p 8000:8000 dispatchlab`. Add OR-Tools with
# `--build-arg EXTRAS="--extra api --extra viz --extra ortools"`.

ARG PYTHON_VERSION=3.12

FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

# --- build: resolve from uv.lock into /app/.venv ------------------------------
FROM python:${PYTHON_VERSION}-slim AS build

COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

ARG EXTRAS="--extra api --extra viz"
WORKDIR /src

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project $EXTRAS

COPY README.md LICENSE ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable $EXTRAS

# --- runtime: the virtual environment only, as a non-root user ----------------
FROM python:${PYTHON_VERSION}-slim

RUN groupadd --system dispatchlab \
    && useradd --system --gid dispatchlab --no-create-home --home-dir /nonexistent dispatchlab

COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1

USER dispatchlab
WORKDIR /app
EXPOSE 8000

# The slim image has no curl; Python's standard library is enough.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status != 200)"]

CMD ["dispatchlab", "serve", "--host", "0.0.0.0", "--port", "8000"]
