# syntax=docker/dockerfile:1
# Mealth API image. Build from the backend/ directory:
#   docker build -t mealth-api backend
#
# Multi-stage: dependencies are resolved from the committed uv.lock in a builder stage,
# and the runtime stage contains only the virtualenv and application code, running as
# an unprivileged user.

FROM python:3.12-slim AS builder
RUN pip install --no-cache-dir uv==0.11.32
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim AS runtime
ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MEALTH_LOG_FORMAT=json
RUN groupadd --system mealth && useradd --system --gid mealth --no-create-home mealth
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY alembic.ini ./
COPY app ./app
COPY migrations ./migrations
USER mealth
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2).status == 200 else 1)"]
# Migrations are run as a separate step (`alembic upgrade head`) before rollout, never
# implicitly at container start.
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
