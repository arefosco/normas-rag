# syntax=docker/dockerfile:1
# Servidor MCP do normas-rag. O índice (normas.db) NÃO vai na imagem: monte /data como volume.

FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 normas \
    && mkdir /data && chown normas:normas /data
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY normas.py ./
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    NORMAS_DB=/data/normas.db \
    NORMAS_CATALOGO=/data/catalogo.yaml
USER normas
VOLUME /data
ENTRYPOINT ["python", "/app/normas.py"]
CMD ["serve"]
