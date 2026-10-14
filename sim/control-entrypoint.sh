#!/bin/sh
# Fencepost sim lab — control-plane startup: migrate, seed, serve.
# Mounted into the apps/control image and used as the compose command.
set -e
cd /app

echo "[simlab] applying alembic migrations"
if ! python -m alembic upgrade head; then
    echo "[simlab] alembic failed; falling back to auto-created tables (dev default)"
fi

echo "[simlab] seeding bot catalog + demo org/site/key (fp_test_dev); idempotent"
python -m fencepost_control.seed

echo "[simlab] starting uvicorn on :8000"
exec uvicorn fencepost_control.main:app --host 0.0.0.0 --port 8000
