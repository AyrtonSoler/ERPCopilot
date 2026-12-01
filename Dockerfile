# Imagen de la API (FastAPI + copiloto). CPU: torch se instala desde el índice
# de PyTorch sin CUDA (ver [tool.uv.sources] en pyproject.toml).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/cache/huggingface

WORKDIR /app

# Dependencias primero (capa que se reutiliza mientras no cambie uv.lock).
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Código de la aplicación, configuración y corpus del RAG.
COPY backend ./backend
COPY data ./data
COPY config ./config
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
# Los modelos (e5, reranker, clasificador de inyección) se descargan la primera
# vez a /cache/huggingface, que en docker-compose es un volumen.
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
