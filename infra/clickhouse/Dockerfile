# Fencepost analytics store: stock ClickHouse plus the repo schema, the init
# script that applies it (and creates the `fp` service user) and a memory cap.
# Build context is this directory:  docker build infra/clickhouse
# Nothing here is a bind mount, so the image deploys anywhere (Coolify, GHCR).
FROM clickhouse/clickhouse-server:26.10-alpine@sha256:1b09f476eb1109522cfc0e8e4ddf6a4305263e7cdd310f7bd1d3fd29dfcb8b33
COPY [0-9][0-9][0-9]_*.sql /schema/
COPY init-schema.sh /docker-entrypoint-initdb.d/01-init-schema.sh
COPY memory.xml /etc/clickhouse-server/config.d/memory.xml
COPY backups.xml /etc/clickhouse-server/config.d/backups.xml
