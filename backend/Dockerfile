# Build from the repo root:  docker build -f backend/Dockerfile .
# (the image needs samples/ to load the Acme data)
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"

COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev

# Bake the search model into the image, so the server never downloads it at startup.
ENV EMBEDDING_CACHE_DIR=/models
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/models')"

COPY backend/ .
COPY samples/ /samples/
# Render sets PORT itself. The agent uses it to reach the Acme API on this same server.
ENV SAMPLES_DIR=/samples PORT=8000

EXPOSE 8000
# Apply migrations, refresh the Acme data if its dates are from an earlier day, update the
# search index if the articles changed, then serve.
CMD ["sh", "-c", "alembic upgrade head && python -m app.acme.seed --if-stale && python -m app.services.ingest --if-stale && uvicorn app.main:app --host 0.0.0.0 --port $PORT"]
