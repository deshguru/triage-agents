FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.22 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

# Dependencies first: this layer is rebuilt only when the lock file changes.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --python /usr/local/bin/python3

COPY src/ src/
COPY data/ data/
COPY scenarios/ scenarios/
RUN uv sync --frozen --no-dev --python /usr/local/bin/python3

RUN useradd --create-home app
USER app

# Cloud Run sets PORT. The mock databases are rebuilt here on every start.
ENV PATH="/app/.venv/bin:$PATH" TRIAGE_DB_DIR=/tmp/triage APP_ENV=prod
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn webapp.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
