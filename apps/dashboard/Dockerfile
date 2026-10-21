# syntax=docker/dockerfile:1
# Fencepost dashboard — production image: the adapter-static SvelteKit SPA
# (product screens + marketing site + docs) behind nginx.
#
# Build context MUST be the repo root so the pnpm workspace resolves:
#   docker build -f apps/dashboard/Dockerfile \
#     --build-arg PUBLIC_CONTROL_URL=https://control.example.com \
#     --build-arg PUBLIC_DECIDE_URL=https://api.example.com \
#     --build-arg PUBLIC_SITE_URL=https://example.com \
#     --build-arg PUBLIC_APP_URL=https://app.example.com \
#     --build-arg PUBLIC_ADMIN_URL=https://admin.example.com .
# The last two are optional: without them website and product share one origin.
# apps/dashboard/Dockerfile.dockerignore trims the context (BuildKit).
#
# $env/dynamic/public values are baked in at BUILD time (adapter-static), so
# both URLs are build args, must be the browser-facing https origins, and the
# build refuses to run without them (an SPA built without PUBLIC_CONTROL_URL
# silently serves its mock data).

FROM node:25-alpine AS build
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
WORKDIR /repo

# Workspace manifests first for layer caching.
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/dashboard/package.json apps/dashboard/package.json
COPY packages/sdk-node/package.json packages/sdk-node/package.json
RUN pnpm install --frozen-lockfile --filter dashboard...

COPY apps/dashboard apps/dashboard
# bots-data.ts imports the operator registry from the workspace root.
COPY packages/bots/bots.json packages/bots/bots.json
RUN pnpm install --frozen-lockfile --filter dashboard...

ARG PUBLIC_CONTROL_URL
ARG PUBLIC_DECIDE_URL
ARG PUBLIC_SITE_URL=
ARG PUBLIC_APP_URL=
ARG PUBLIC_ADMIN_URL=
ENV PUBLIC_CONTROL_URL=${PUBLIC_CONTROL_URL} PUBLIC_DECIDE_URL=${PUBLIC_DECIDE_URL} \
    PUBLIC_SITE_URL=${PUBLIC_SITE_URL} PUBLIC_APP_URL=${PUBLIC_APP_URL} PUBLIC_ADMIN_URL=${PUBLIC_ADMIN_URL}
RUN test -n "$PUBLIC_CONTROL_URL" || { echo "PUBLIC_CONTROL_URL build arg is required" >&2; exit 1; }
RUN test -n "$PUBLIC_DECIDE_URL" || { echo "PUBLIC_DECIDE_URL build arg is required" >&2; exit 1; }
RUN pnpm --filter dashboard build

# Current stable nginx, master and workers as uid 101, listening on 8080.
FROM nginxinc/nginx-unprivileged:1.31.6-alpine@sha256:884e0b7f42f303641b0f4e78755aea647521dca0b89ca3be7992ad78b5c07434
COPY --from=build /repo/apps/dashboard/build /usr/share/nginx/html
COPY apps/dashboard/nginx.conf /etc/nginx/conf.d/default.conf
COPY apps/dashboard/nginx-headers.conf /etc/nginx/snippets/fencepost-headers.conf
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=5 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
