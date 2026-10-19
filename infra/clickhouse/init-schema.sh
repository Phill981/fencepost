#!/bin/bash
# Fencepost ClickHouse init (runs inside /docker-entrypoint-initdb.d). Shared by
# the sim lab (bind-mounted, sim/docker-compose.yml) and the production image
# (infra/clickhouse/Dockerfile).
#
# The stock entrypoint applies *.sql files with the default database, not
# $CLICKHOUSE_DB, so we apply the repo schema ourselves with an explicit
# --database. Every infra/clickhouse/NNN_*.sql migration (mounted at /schema)
# is applied in lexical order; each one is idempotent (CREATE ... IF NOT
# EXISTS / ALTER ... ADD COLUMN IF NOT EXISTS), so an already-existing lab
# database picks up new columns on the next container start. We also create
# a SQL-managed service user `fp` whose DEFAULT DATABASE is $CLICKHOUSE_DB:
# the decide service issues a bare `INSERT INTO events`, and the control
# plane posts bare SELECTs, so the default database must be the one holding
# the table.
#
# The fp password is CLICKHOUSE_FP_PASSWORD, else CLICKHOUSE_PASSWORD (one
# secret for both users in production), else the lab's "fencepost".
#
# Everything is idempotent; CLICKHOUSE_ALWAYS_RUN_INITDB_SCRIPTS=1 re-runs it
# safely on every container start (a changed password is applied then). To
# migrate a running lab without a restart: `make -C sim migrate` (or run this
# script via docker exec).
set -e

DB="${CLICKHOUSE_DB:-fencepost}"
FP_PASSWORD="${CLICKHOUSE_FP_PASSWORD:-${CLICKHOUSE_PASSWORD:-fencepost}}"

ch() {
    clickhouse-client --host 127.0.0.1 \
        --user "${CLICKHOUSE_USER:-default}" \
        --password "${CLICKHOUSE_PASSWORD:-}" \
        "$@"
}

echo "clickhouse-init: ensuring database ${DB}"
ch -q "CREATE DATABASE IF NOT EXISTS \`${DB}\`"

shopt -s nullglob
for f in /schema/[0-9][0-9][0-9]_*.sql; do
    echo "clickhouse-init: applying ${f} into ${DB}"
    ch --database "${DB}" --multiquery < "${f}"
done

echo "clickhouse-init: creating service user fp (default database ${DB})"
ch -q "CREATE USER IF NOT EXISTS fp IDENTIFIED WITH sha256_password BY '${FP_PASSWORD}' DEFAULT DATABASE \`${DB}\`"
ch -q "ALTER USER fp IDENTIFIED WITH sha256_password BY '${FP_PASSWORD}' DEFAULT DATABASE \`${DB}\`"
ch -q "GRANT SELECT, INSERT, CREATE, ALTER ON \`${DB}\`.* TO fp"

echo "clickhouse-init: done"
