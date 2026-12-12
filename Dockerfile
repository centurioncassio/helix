# Public demo (ADR-0014, ADR-0016): the API serves the web interface and the API on $PORT; the
# worker is internal; offline LLM.
FROM ghcr.io/astral-sh/uv:0.13.15@sha256:9e1afff0fa28872489c48436636abdb8b81f1a7cb4ad2052e73cb28b834f0027 AS uv

FROM python:3.14-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS base
ENV PYTHONUNBUFFERED=1 \
    PATH=/app/.venv/bin:$PATH \
    HELIX_LLM_MODE=offline \
    HELIX_APPROVAL_LIMIT=150.00
WORKDIR /app

FROM node:24.19-slim@sha256:a9f5f7c91a432850b2a8a7797adf5eadb6c733ceed61167806cee7ea7fbc29df AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --ignore-scripts
COPY web ./
RUN npm run build

FROM base AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src src
COPY prompts prompts
COPY data/llm_recordings data/llm_recordings
RUN uv sync --locked --no-dev && python -m compileall -q src
COPY alembic.ini ./
COPY migrations migrations
COPY data/demo data/demo
# The batch is processed here: at 0.1 CPU it would not fit in a reasonable boot.
RUN python -m helix.demo.batch /demo-state

FROM base
RUN useradd --system --create-home --uid 10001 helix \
    && install -d -o helix -g helix /var/lib/helix
COPY --from=build /app/.venv .venv
COPY --from=build /app/src src
COPY --from=build /app/prompts prompts
COPY --from=build /app/data/llm_recordings data/llm_recordings
COPY --from=build /demo-state /demo-state
COPY --from=web /web/dist web/dist
ENV HELIX_DEMO_STATE_DIR=/demo-state \
    HELIX_WEB_DIR=/app/web/dist \
    HELIX_DEMO_RUNTIME_DIR=/var/lib/helix/state \
    PORT=10000
USER helix
EXPOSE 10000
CMD ["python", "-m", "helix.demo.supervisor"]
