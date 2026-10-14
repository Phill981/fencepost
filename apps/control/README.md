# Fencepost Control Plane

FastAPI service that manages everything around the Go decision API: orgs, users,
sites, API keys, policies, allowlists, the bot-family catalog, usage, events,
alerts and Stripe billing. It also serves the internal API the decision API
calls for entitlements, compiled policies and usage ingestion.

## Run it

Requires [uv](https://docs.astral.sh/uv/) (Python 3.12 is fetched automatically).

```bash
cd apps/control
uv sync
uv run python -m fencepost_control.seed      # bot catalog + demo org/user/site/key
uv run uvicorn fencepost_control.main:app --reload --port 8000
```

- Health: `GET http://localhost:8000/healthz`
- OpenAPI docs: `http://localhost:8000/docs`
- Sign in: `POST /auth/magic-link {"email": "you@example.com"}` — in dev the link
  is logged to the console instead of being emailed; open it to get a session cookie.
- Demo internal call:
  `curl -H 'X-Internal-Token: dev-internal-token' 'localhost:8000/internal/v1/entitlements?key=fp_test_dev'`

### Tests & lint

```bash
uv run pytest
uv run ruff check .
```

### Database

Default is SQLite (`sqlite+aiosqlite:///./dev.db`); tables are auto-created at
startup in dev. For Postgres (docker-compose service in `infra/`):

```bash
export FENCEPOST_DATABASE_URL=postgresql+psycopg://fencepost:fencepost@localhost:5432/fencepost
uv run alembic upgrade head
```

Migrations live in `migrations/` (one initial revision). `alembic` reads
`FENCEPOST_DATABASE_URL` and converts the async driver suffix automatically.

## Configuration

All settings are pydantic-settings, env-prefixed `FENCEPOST_` (a local `.env` is read too):

| Variable | Default | Purpose |
| --- | --- | --- |
| `FENCEPOST_DATABASE_URL` | `sqlite+aiosqlite:///./dev.db` | SQLAlchemy async URL |
| `FENCEPOST_SECRET_KEY` | `dev-secret-change-me` | signs sessions + magic links |
| `FENCEPOST_INTERNAL_TOKEN` | `dev-internal-token` | `X-Internal-Token` for `/internal/v1/*` |
| `FENCEPOST_BASE_URL` | `http://localhost:8000` | used in magic links / OAuth redirects |
| `FENCEPOST_DASHBOARD_URL` | `http://localhost:5173` | post-login redirect target |
| `FENCEPOST_RESEND_API_KEY` | unset | unset → ConsoleEmailer (logs); set → Resend |
| `FENCEPOST_GITHUB_CLIENT_ID/SECRET` | unset | unset → `/auth/github` returns 503 |
| `FENCEPOST_STRIPE_SECRET_KEY` | unset | unset → FakeStripe (offline dev/tests) |
| `FENCEPOST_STRIPE_WEBHOOK_SECRET` | unset | webhook signature verification |
| `FENCEPOST_CLICKHOUSE_URL` | unset | unset → events endpoint returns demo data |
| `FENCEPOST_ENABLE_SCHEDULER` | `false` | run the daily job as an asyncio loop |
| `FENCEPOST_AUTO_CREATE_DB` | `true` | create tables at startup (use alembic in prod) |

## API overview

Auth (`/auth/*`): `POST /auth/magic-link`, `GET /auth/callback?token=`,
`GET /auth/github` (+callback), `POST /auth/logout`, `GET /auth/me`.
Sessions are itsdangerous-signed cookies.

Dashboard/management API (`/api/v1/*`, session cookie **or** `Authorization:
Bearer <mgmt token>`, org-scoped):

- `orgs` — CRUD, members (invite by email), mgmt tokens (secret shown once), audit log
- `orgs/{id}/sites` + `sites/{id}` — sites CRUD (plan limits enforced)
- `sites/{id}/keys` — create (`fp_live_…`/`fp_test_…`, secret shown **once**,
  sha256 at rest), rotate (old key gets a 24h overlap window), masked list
- `sites/{id}/policy` — GET current, `PUT …/draft`, `POST …/compile`
  (validates, bumps version, writes `route_rules` + audit log). Compiled JSON
  is exactly the contract the Go decision API consumes.
- `sites/{id}/robots.txt` — Disallow lines for families the active policy blocks
- `sites/{id}/allowlist` — CRUD
- `bot-families` — read-only catalog
- `sites/{id}/usage` — hourly counters; `sites/{id}/events` — ClickHouse proxy,
  or deterministic demo data (`"demo": true`) when `CLICKHOUSE_URL` is unset
- `sites/{id}/alert-rules` + `alert-events` — alert rules CRUD and fired events
- `orgs/{id}/billing` — summary, `…/checkout`, `…/spend-cap`; `GET /api/v1/billing/plans`

Internal API (`/internal/v1/*`, header `X-Internal-Token`):

- `GET /entitlements?key=<secret>` → `{site_id, plan, status}`; 404 unknown,
  402 when suspended; updates `last_seen_at/_host`
- `GET /policies/{site_id}` → latest compiled policy JSON
- `POST /usage` → batched hourly counters, upserted into `usage_hourly`

Webhooks: `POST /webhooks/stripe` — `checkout.session.completed` activates the
plan, `invoice.payment_failed` starts a 7-day grace, `customer.subscription.deleted`
downgrades to free. New orgs get a 14-day growth trial; the daily job
(`fencepost_control.services.jobs.run_daily_tasks`) enforces trial/grace expiry
and spend caps, reports metered usage to Stripe, and evaluates alert rules
(new family / traffic spike / block-rate jump → console email + Slack webhook).

## Plans

| Plan | Price | Sites | Decisions/mo |
| --- | --- | --- | --- |
| free | €0 | 1 | 500k |
| starter | €19 | 3 | 5M |
| growth | €79 | 10 | 30M |
| scale | €249 | unlimited | 150M |

Overage: €1 per 100k decisions; customers can set an org spend cap.
