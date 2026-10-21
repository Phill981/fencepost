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
# two SQL-managed service users whose DEFAULT DATABASE is $CLICKHOUSE_DB
# (decide issues a bare `INSERT INTO events`, the control plane bare SELECTs):
#
#   fp         the control plane: SELECT, plus ALTER DELETE for site purges and
#              data-subject deletions (`ALTER TABLE … DELETE`, `DELETE FROM`)
#   fp_ingest  decide and the scorer: INSERT (events, crawl_ledger,
#              features), plus SELECT on exactly the events columns the
#              events_hourly materialized view reads — ClickHouse runs the
#              view as the inserting user, and an async insert with
#              wait_for_async_insert=0 would drop the rows silently without it
#
# Passwords: CLICKHOUSE_FP_PASSWORD and CLICKHOUSE_INGEST_PASSWORD (production
# sets both, distinct from the admin's CLICKHOUSE_PASSWORD); the lab falls
# back to "fencepost". They go into SQL and into connection URLs, so only
# letters, digits and ._~- are accepted.
#
# Everything is idempotent; CLICKHOUSE_ALWAYS_RUN_INITDB_SCRIPTS=1 re-runs it
# safely on every container start (a changed password or grant is applied
# then). To migrate a running lab without a restart: `make -C sim migrate` (or
# run this script via docker exec).
set -e

DB="${CLICKHOUSE_DB:-fencepost}"
FP_PASSWORD="${CLICKHOUSE_FP_PASSWORD:-fencepost}"
INGEST_PASSWORD="${CLICKHOUSE_INGEST_PASSWORD:-${FP_PASSWORD}}"

if [[ ! "${DB}" =~ ^[A-Za-z0-9_]+$ ]]; then
    echo "clickhouse-init: CLICKHOUSE_DB may only contain letters, digits and _" >&2
    exit 1
fi
for var in FP_PASSWORD INGEST_PASSWORD; do
    if [[ ! "${!var}" =~ ^[A-Za-z0-9._~-]+$ ]]; then
        echo "clickhouse-init: ${var/_PASSWORD/} password may only contain letters, digits and ._~- (openssl rand -hex 32)" >&2
        exit 1
    fi
done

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

service_user() { # name password grant
    echo "clickhouse-init: service user $1 (default database ${DB}): $3"
    ch -q "CREATE USER IF NOT EXISTS $1 IDENTIFIED WITH sha256_password BY '$2' DEFAULT DATABASE \`${DB}\`"
    ch -q "ALTER USER $1 IDENTIFIED WITH sha256_password BY '$2' DEFAULT DATABASE \`${DB}\`"
    # Drop whatever an earlier version granted, then grant exactly this.
    ch -q "REVOKE ALL ON *.* FROM $1"
    ch -q "GRANT $3 ON \`${DB}\`.* TO $1"
}
service_user fp "${FP_PASSWORD}" "SELECT, ALTER DELETE"
service_user fp_ingest "${INGEST_PASSWORD}" "INSERT"
ch -q "GRANT SELECT(ts, site_id, family, verdict, sample_rate, fastpath) ON \`${DB}\`.events TO fp_ingest"

echo "clickhouse-init: done"
