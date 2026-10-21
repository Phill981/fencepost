#!/usr/bin/env bash
# Local multi-host setup: the website on http://localhost:5173, the product
# on http://app.localhost:5173 and the admin panel on
# http://admin.localhost:5173, against a real control plane on :8000.
#
#   pnpm dev:split                                  # from the repo root
#   FP_DASH_PORT=5273 FP_CONTROL_PORT=8100 pnpm dev:split
#
# The browser never talks to the control plane's own port: Vite proxies
# /_control/* to it on whichever host the page is on (vite.config.ts), so the
# session cookie is first-party on app.localhost and SameSite=Lax holds
# (localhost:8000 would be a different site from app.localhost). The control
# plane reads apps/control/.env (Resend key, senders, admin addresses; see
# apps/control/.env.example); the URLs below override what that file says.
# Without a Resend key, sign-in links show up as the dashed "dev only" button
# and nothing is emailed; with one, they arrive by email.
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
dash_port="${FP_DASH_PORT:-5173}"
control_port="${FP_CONTROL_PORT:-8000}"
site="http://localhost:${dash_port}"
app="http://app.localhost:${dash_port}"
admin="http://admin.localhost:${dash_port}"

pids=()
cleanup() {
	for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
	wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

(
	cd "$repo/apps/control"
	[ -f .env ] && echo "  control plane: reading apps/control/.env"
	export FENCEPOST_ENVIRONMENT="${FENCEPOST_ENVIRONMENT:-dev}"
	# The schema comes from Alembic, never from create_all: a dev.db that
	# create_all made long ago has no alembic_version and misses every column
	# added since, so it is moved aside once (it holds only local test data).
	if [ -f dev.db ] && ! uv run python -c 'import sqlite3,sys; sys.exit(0 if sqlite3.connect("dev.db").execute("select 1 from sqlite_master where name=\"alembic_version\"").fetchone() else 1)'; then
		aside="dev.db.pre-alembic-$(date +%Y%m%d-%H%M%S)"
		mv dev.db "$aside"
		echo "  control plane: dev.db had no migration history, moved to apps/control/$aside"
	fi
	uv run alembic upgrade head >/dev/null
	echo "  control plane: database migrated (alembic upgrade head)"
	# Bot catalog, the lab org and the FENCEPOST_ADMIN_EMAILS accounts (the
	# first one owns the lab org), so an admin can sign in on a fresh dev.db.
	uv run python -m fencepost_control.seed >/dev/null
	echo "  control plane: seeded (bot catalog, lab org, admin accounts)"
	# The control plane defaults to production rules; this is a dev run.
	FENCEPOST_AUTO_CREATE_DB=0 \
		FENCEPOST_DASHBOARD_URL="$app" \
		FENCEPOST_SITE_URL="$site" \
		FENCEPOST_ADMIN_URL="$admin" \
		FENCEPOST_BASE_URL="$app/_control" \
		FENCEPOST_CORS_ORIGINS="" \
		exec uv run uvicorn fencepost_control.main:app --reload --host 127.0.0.1 --port "$control_port"
) &
pids+=($!)

(
	cd "$repo/apps/dashboard"
	PUBLIC_CONTROL_URL=/_control \
		PUBLIC_SITE_URL="$site" \
		PUBLIC_APP_URL="$app" \
		PUBLIC_ADMIN_URL="$admin" \
		FP_DEV_CONTROL_PROXY="http://127.0.0.1:${control_port}" \
		exec pnpm exec vite dev --port "$dash_port" --strictPort
) &
pids+=($!)

echo
echo "  website:  $site"
echo "  product:  $app/login   (control plane on 127.0.0.1:${control_port}, via /_control)"
echo "  admin:    $admin/admin   (dev: a FENCEPOST_ADMIN_EMAILS address from apps/control/.env signs straight in)"
echo
# Stop both when either exits (bash 3.2 on macOS has no `wait -n`).
while kill -0 "${pids[0]}" 2>/dev/null && kill -0 "${pids[1]}" 2>/dev/null; do sleep 1; done
