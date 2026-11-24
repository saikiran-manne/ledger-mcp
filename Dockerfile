# syntax=docker/dockerfile:1

# ---- build: resolve the locked dependencies into a virtualenv -------------------------------
FROM python:3.12-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# Dependencies first, for layer caching.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# ---- runtime: only the virtualenv, as a non-root user ------------------------------------
FROM python:3.12-slim
RUN useradd --create-home --uid 10001 ledger \
    && mkdir /data \
    && chown ledger:ledger /data

COPY --from=builder --chown=ledger:ledger /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    LEDGER_DATABASE_URL=sqlite:////data/ledger.db \
    LEDGER_HOST=0.0.0.0

USER ledger
VOLUME ["/data"]
EXPOSE 8000

# stdio by default (run with `docker run -i`); set LEDGER_TRANSPORT=http for HTTP.
ENTRYPOINT ["ledger-mcp"]
