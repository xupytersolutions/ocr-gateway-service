FROM python:3.12-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
WORKDIR /app

COPY pyproject.toml uv.lock .python-version README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev

EXPOSE 8012
CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8012", "--app-dir", "src"]
