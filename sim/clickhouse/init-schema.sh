#!/bin/bash
# Fencepost sim lab — ClickHouse init (runs inside /docker-entrypoint-initdb.d).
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
# Everything is idempotent; CLICKHOUSE_ALWAYS_RUN_INITDB_SCRIPTS=1 re-runs it
# safely on every container start. To migrate a running lab without a
# restart: `make -C sim migrate` (or run this script via docker exec).
set -e

DB="${CLICKHOUSE_DB:-fencepost}"

ch() {
    clickhouse-client --host 127.0.0.1 \
        --user "${CLICKHOUSE_USER:-default}" \
        --password "${CLICKHOUSE_PASSWORD:-}" \
        "$@"
}

echo "simlab-init: ensuring database ${DB}"
ch -q "CREATE DATABASE IF NOT EXISTS \`${DB}\`"

shopt -s nullglob
for f in /schema/[0-9][0-9][0-9]_*.sql; do
    echo "simlab-init: applying ${f} into ${DB}"
    ch --database "${DB}" --multiquery < "${f}"
done

echo "simlab-init: creating service user fp (default database ${DB})"
ch -q "CREATE USER IF NOT EXISTS fp IDENTIFIED WITH plaintext_password BY 'fencepost' DEFAULT DATABASE \`${DB}\`"
ch -q "GRANT SELECT, INSERT, CREATE, ALTER ON \`${DB}\`.* TO fp"

echo "simlab-init: done"
