# syntax=docker/dockerfile:1
# Fencepost sim lab — dashboard image.
# Build context MUST be the repo root (compose sets `context: ..`) so the pnpm
# workspace (pnpm-workspace.yaml + lockfile) resolves.
#
# The dashboard is an adapter-static SPA; $env/dynamic/public values are baked
# in at BUILD time, so PUBLIC_CONTROL_URL must be the browser-facing control
# URL (http://localhost:8000 for the lab) and is passed as a build ARG.

FROM node:26-alpine AS build
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
WORKDIR /repo

# Workspace manifests first for layer caching.
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/dashboard/package.json apps/dashboard/package.json
COPY packages/sdk-node/package.json packages/sdk-node/package.json
RUN pnpm install --frozen-lockfile --filter dashboard...

# Sources (node_modules/.svelte-kit/build excluded via
# sim/dashboard.Dockerfile.dockerignore; pnpm install below repairs links
# regardless, so a missing dockerignore only costs build time).
COPY apps/dashboard apps/dashboard
# bots-data.ts imports the versioned operator registry from the workspace
# root (packages/bots/bots.json), so the build needs it in the image too.
COPY packages/bots/bots.json packages/bots/bots.json
RUN pnpm install --frozen-lockfile --filter dashboard...

ARG PUBLIC_CONTROL_URL=http://localhost:8000
ENV PUBLIC_CONTROL_URL=${PUBLIC_CONTROL_URL}
# The status page polls the decision API's /healthz from the browser.
ARG PUBLIC_DECIDE_URL=http://localhost:8100
ENV PUBLIC_DECIDE_URL=${PUBLIC_DECIDE_URL}
# Website and product hosts (empty = one origin, as before the split).
ARG PUBLIC_SITE_URL=
ARG PUBLIC_APP_URL=
ARG PUBLIC_ADMIN_URL=
ENV PUBLIC_SITE_URL=${PUBLIC_SITE_URL} PUBLIC_APP_URL=${PUBLIC_APP_URL} PUBLIC_ADMIN_URL=${PUBLIC_ADMIN_URL}
RUN pnpm --filter dashboard build

FROM nginxinc/nginx-unprivileged:1.31.7-alpine@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e
COPY --from=build /repo/apps/dashboard/build /usr/share/nginx/html
COPY sim/nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
