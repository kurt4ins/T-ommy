# syntax=docker/dockerfile:1
FROM python:3.13-slim AS runtime

RUN pip install --no-cache-dir --root-user-action=ignore "uv==0.11.32"

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_DEV=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# Dependencies change rarely: install them in their own layer.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-install-project

COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked

RUN useradd --system --uid 1001 app
USER app

EXPOSE 8000
CMD ["uvicorn", "tnavigator.app:app", "--host", "0.0.0.0", "--port", "8000"]
