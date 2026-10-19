# Fencepost control plane. Build context is the REPO ROOT (the image carries
# packages/bots/bots.json so the seed loads the full operator catalog):
#   docker build -f apps/control/Dockerfile .
# apps/control/Dockerfile.dockerignore trims the context (BuildKit).
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS builder
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY apps/control/pyproject.toml apps/control/uv.lock ./
# The otel extra keeps FENCEPOST_OTEL_ENDPOINT usable (dormant while unset).
RUN uv sync --frozen --no-install-project --no-dev --extra otel
COPY apps/control/ .
RUN uv sync --frozen --no-dev --extra otel

FROM python:3.12-slim-bookworm
WORKDIR /app
RUN useradd --create-home fencepost
COPY --from=builder --chown=fencepost:fencepost /app /app
COPY --chown=fencepost:fencepost packages/bots/bots.json /app/data/bots.json
USER fencepost
ENV PATH="/app/.venv/bin:$PATH" \
    FENCEPOST_BOTS_FILE=/app/data/bots.json \
    FENCEPOST_AUTO_CREATE_DB=0
EXPOSE 8000
# Migrate + seed the catalog + serve (see docker-entrypoint.sh). Override the
# command to run anything else, e.g. the CLI: fencepost-control emails list
CMD ["/app/docker-entrypoint.sh"]
