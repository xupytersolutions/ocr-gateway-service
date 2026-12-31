FROM python:3.12-slim AS runtime
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
WORKDIR /app

COPY pyproject.toml uv.lock .python-version README.md ./
COPY src ./src
# rapid-table depends on opencv-python (non-headless): needs GL/X11 libs.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libxcb1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
RUN uv sync --frozen --no-dev
# Pre-download the SLANet-plus ONNX model into the image (worker-only);
# PP-DocLayoutV4 (137 MB) is mounted at runtime via DOCLAYOUT_MODEL_PATH.
RUN .venv/bin/python -c "from rapid_table import RapidTable, RapidTableInput; from rapid_table.main import ModelType; RapidTable(RapidTableInput(model_type=ModelType.SLANETPLUS, use_ocr=False))"

EXPOSE 8012
CMD [".venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8012", "--app-dir", "src"]
