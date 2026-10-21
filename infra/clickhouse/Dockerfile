# Fencepost analytics store: stock ClickHouse plus the repo schema, the init
# script that applies it (and creates the `fp` service user) and a memory cap.
# Build context is this directory:  docker build infra/clickhouse
# Nothing here is a bind mount, so the image deploys anywhere (Coolify, GHCR).
FROM clickhouse/clickhouse-server:26.6-alpine@sha256:cc35536b7f4a2e552576cffa19b165e182b6e1df7695aa453d4d64b5ed15b713
COPY [0-9][0-9][0-9]_*.sql /schema/
COPY init-schema.sh /docker-entrypoint-initdb.d/01-init-schema.sh
COPY memory.xml /etc/clickhouse-server/config.d/memory.xml
COPY backups.xml /etc/clickhouse-server/config.d/backups.xml
