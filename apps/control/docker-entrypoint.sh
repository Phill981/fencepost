#!/bin/sh
# Fencepost control plane — container start: migrate, seed the catalog, serve.
#
# Alembic is the only schema authority on Postgres (FENCEPOST_AUTO_CREATE_DB=0
# in the image): a failed migration stops the container instead of hiding
# drift behind auto-created tables. The seed is idempotent; outside dev/test it
# creates nothing but the bot-family catalog (FENCEPOST_SEED_DEMO=1 forces the
# demo org + fp_test_dev key, FENCEPOST_SEED_DEMO=0 turns it off anywhere).
# FENCEPOST_MIGRATE_ON_START=0 / FENCEPOST_SEED_ON_START=0 skip a step, e.g.
# for a second replica that must not race the first one.
set -e
cd /app

if [ "${FENCEPOST_MIGRATE_ON_START:-1}" = "1" ]; then
    echo "[control] applying alembic migrations"
    python -m alembic upgrade head
fi

if [ "${FENCEPOST_SEED_ON_START:-1}" = "1" ]; then
    case "${FENCEPOST_SEED_DEMO:-}" in
        1 | true | yes) demo="--demo" ;;
        0 | false | no) demo="--no-demo" ;;
        *) demo="" ;;
    esac
    echo "[control] seeding the bot catalog${demo:+ ($demo)}"
    python -m fencepost_control.seed $demo
fi

echo "[control] starting uvicorn on :${PORT:-8000}"
exec uvicorn fencepost_control.main:app --host 0.0.0.0 --port "${PORT:-8000}" "$@"
