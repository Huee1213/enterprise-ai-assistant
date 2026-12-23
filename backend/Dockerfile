FROM python:3.12-slim AS base

COPY --from=ghcr.io/astral-sh/uv:0.7 /uv /uvx /bin/

ENV LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PYTHONIOENCODING=utf-8 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/root \
    HF_HUB_DISABLE_XET=1 \
    HF_HUB_DISABLE_PROGRESS_BARS=1 \
    UV_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY alembic ./alembic
COPY alembic.ini entrypoint.sh ./
RUN chmod +x /app/entrypoint.sh && \
    uv sync --frozen --no-dev

# Pre-bake the default FastEmbed local model into the image so offline/fresh starts work reliably.
ARG EMBEDDING_MODEL=BAAI/bge-small-en-v1.5
RUN uv run --no-sync python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='${EMBEDDING_MODEL}', cache_dir='/root/.cache/fastembed')" \
    || HF_ENDPOINT=https://hf-mirror.com uv run --no-sync python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='${EMBEDDING_MODEL}', cache_dir='/root/.cache/fastembed')"

RUN mkdir -p /app/data/documents /app/data/avatars

EXPOSE 8000

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["uv", "run", "--no-sync", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
