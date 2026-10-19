#!/bin/sh
# Fencepost sim lab — control-plane startup: migrate, seed, serve.
# Mounted into the apps/control image and used as the compose command.
set -e
cd /app

echo "[simlab] applying alembic migrations"
# Alembic is the only schema authority on Postgres (FENCEPOST_AUTO_CREATE_DB=0).
# A failed migration stops the container: falling back to auto-created tables
# used to hide drift (tables created outside Alembic made every later upgrade
# fail with DuplicateTable, so newer migrations never ran).
python -m alembic upgrade head

echo "[simlab] seeding bot catalog + demo org/site/key (fp_test_dev) + testbed mgmt token; idempotent"
python -m fencepost_control.seed

echo "[simlab] starting uvicorn on :8000"
exec uvicorn fencepost_control.main:app --host 0.0.0.0 --port 8000
