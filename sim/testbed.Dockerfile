# syntax=docker/dockerfile:1
# Fencepost sim lab — install testbed image (apps/testbed).
# Build context MUST be the repo root (compose sets `context: ..`) so the pnpm
# workspace resolves and @fencepost/node comes from packages/sdk-node.

FROM node:26-alpine AS build
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
WORKDIR /repo

COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/testbed/package.json apps/testbed/package.json
COPY packages/sdk-node/package.json packages/sdk-node/package.json
RUN pnpm install --frozen-lockfile --filter testbed...

COPY packages/sdk-node packages/sdk-node
COPY apps/testbed apps/testbed
RUN pnpm install --frozen-lockfile --filter testbed...
RUN pnpm --filter @fencepost/node build && pnpm --filter testbed build

# Next's standalone output: the server plus the traced node_modules only.
FROM node:26-alpine
WORKDIR /app
ENV NODE_ENV=production PORT=8090 HOSTNAME=0.0.0.0
COPY --from=build /repo/apps/testbed/.next/standalone ./
COPY --from=build /repo/apps/testbed/public ./apps/testbed/public
COPY --from=build /repo/apps/testbed/.next/static ./apps/testbed/.next/static
EXPOSE 8090
CMD ["node", "apps/testbed/server.js"]
