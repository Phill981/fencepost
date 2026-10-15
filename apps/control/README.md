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
| `FENCEPOST_INTERNAL_TOKEN` | `dev-internal-token` | `X-Internal-Token` for `/internal/v1/*` (compared in constant time) |
| `FENCEPOST_ENVIRONMENT` | `dev` | anything but `dev`/`test` refuses to start while `FENCEPOST_SECRET_KEY` or `FENCEPOST_INTERNAL_TOKEN` is empty or at its dev default; `production` also marks session cookies `Secure` |
| `FENCEPOST_BASE_URL` | `http://localhost:8000` | used in magic links / OAuth redirects |
| `FENCEPOST_DASHBOARD_URL` | `http://localhost:5173` | post-login redirect target |
| `FENCEPOST_RESEND_API_KEY` | unset | unset → ConsoleEmailer (logs); set → Resend |
| `FENCEPOST_ALERT_FROM` | `""` | From address for low-confidence alert emails. Sending stays OFF (console logging) until **both** `FENCEPOST_RESEND_API_KEY` and `FENCEPOST_ALERT_FROM` are set |
| `FENCEPOST_LOWCONF_MIN` | `50` | unsure-band (score 20–60) events per family×route per hour on enforced traffic before a low-confidence email is composed |
| `FENCEPOST_DIGEST_WEEKDAY` | `monday` | Weekday the "Your week in bots" digest goes out (English day name, case-insensitive). Empty string disables the digest |
| `FENCEPOST_EMAIL_OUTBOX_DIR` | `""` | Where the console emailer saves each email's HTML part (path is logged). Empty = `<temp dir>/fencepost-emails` |
| `FENCEPOST_COMPANY_NAME`, `_LEGAL_FORM`, `_ADDRESS`, `_REGISTER`, `_VAT_ID`, `_EMAIL` | `[placeholders]` | Impressum data in every email footer; keep in sync with `apps/dashboard/src/lib/legal/company.ts` |
| `FENCEPOST_SITE_URL` | `""` | Public website for the Impressum/privacy links in emails. Empty = `FENCEPOST_DASHBOARD_URL` |
| `FENCEPOST_METRICS_ENABLED` | `1` | Serve the Prometheus-compatible `GET /metrics` endpoint |
| `FENCEPOST_METRICS_TOKEN` | `""` | When set, `/metrics` requires `Authorization: Bearer <token>`; unset means unauthenticated, which is fine inside a private network |
| `FENCEPOST_OTEL_ENDPOINT` | `""` | OTLP/HTTP collector base URL (e.g. `http://jaeger:4318`). Empty = tracing never initialises and the OpenTelemetry packages are not even imported |
| `FENCEPOST_OTEL_SAMPLE_RATIO` | `1.0` | Trace sampling ratio when tracing is on |
| `FENCEPOST_GITHUB_CLIENT_ID/SECRET` | unset | unset → `/auth/github` returns 503 |
| `FENCEPOST_STRIPE_SECRET_KEY` | unset | unset → FakeStripe (offline dev/tests) |
| `FENCEPOST_STRIPE_WEBHOOK_SECRET` | unset | webhook signature verification |
| `FENCEPOST_CLICKHOUSE_URL` | unset | ClickHouse HTTP URL (e.g. `http://fencepost:fencepost@clickhouse:8123/?database=fencepost`); unset → events + dashboard stats return demo data |
| `FENCEPOST_CLICKHOUSE_URL_EU` / `FENCEPOST_CLICKHOUSE_URL_US` | unset | Per-data-region ClickHouse. `_EU` overrides `FENCEPOST_CLICKHOUSE_URL` (which is the eu store); `_US` enables the us region. Each site is read only from its own region's store (`Site.data_region`); a region without a store serves demo data, never another region's. Multi-site views (portfolio, benchmarks, client reports) query each region for its own sites and merge in Python. See `services/regions.py` for when a site's region may change |
| `FENCEPOST_OPEN_DASHBOARD` | `false` | `1` → the dashboard-compat API needs no session and resolves to the first active site (lab mode) |
| `FENCEPOST_CORS_ORIGINS` | `http://localhost:5173,http://localhost:8080` | comma-separated CORS origins (credentials allowed) |
| `FENCEPOST_ENABLE_SCHEDULER` | `false` | run the daily job as an asyncio loop |
| `FENCEPOST_AUTO_CREATE_DB` | `true` | create tables at startup (use alembic in prod) |

## Emails

Every email is rendered from Jinja2 templates in
`src/fencepost_control/emails/templates/`: one shared layout (table-based,
inline styles in the dashboard's tokens, a `prefers-color-scheme: dark`
block), a plain-text part (`<name>.txt`, whose `subject` block is the subject)
and an HTML part (`<name>.html`). The footer carries the Impressum data from
`FENCEPOST_COMPANY_*`; notification emails (digest, alerts, low-confidence,
anomaly, content theft) also link to the dashboard's Alerts screen to manage
notifications.

| Template | Sent by |
| --- | --- |
| `magic_link`, `signup_confirmation` | `POST /auth/magic-link` (sign-up wording when the address has no account yet) |
| `member_invite` | `POST /api/v1/orgs/{id}/members` |
| `alert` (`new_family`, `spike`, `block_rate`) | `services/alerts.py`, per email destination of a rule |
| `low_confidence`, `anomaly`, `content_theft`, `weekly_digest` | the hourly/weekly jobs |
| `payment_failed`, `invoice_paid` | Stripe webhook (`invoice.payment_failed`, `invoice.paid`; a paid invoice also ends a grace period and reactivates suspended sites) |
| `trial_ending` | the daily job, once per trial, 3 days before it ends (marked in the audit log) |

Nothing is sent by default: without `FENCEPOST_RESEND_API_KEY` (and, for
alerts, `FENCEPOST_ALERT_FROM`) the console emailer logs subject + text and
saves the HTML part to `FENCEPOST_EMAIL_OUTBOX_DIR`, logging the file path.

Preview every template with sample data (nothing is sent):

```bash
uv run fencepost-control emails list
uv run fencepost-control emails preview all --out /tmp/fencepost-email-previews   # + index.html
uv run fencepost-control emails preview weekly_digest --env   # with your FENCEPOST_* settings
```

`tests/test_email_templates.py` snapshots subject + text of each template
(`tests/snapshots/emails/`; regenerate with `UPDATE_SNAPSHOTS=1`) and checks the
HTML is well-formed.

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

## Serving the dashboard

The SvelteKit dashboard (apps/dashboard) talks to a flat **dashboard-compat
API** under `/api/v1` whose paths, query params and response shapes mirror its
client (`src/lib/api/index.ts` + `metadata.ts`) exactly — a wrong shape makes
the dashboard silently fall back to its built-in mock. To run it against real
data:

```bash
export FENCEPOST_OPEN_DASHBOARD=1                     # lab mode: no session needed
export FENCEPOST_CLICKHOUSE_URL='http://fencepost:fencepost@localhost:8123/?database=fencepost'
uv run python -m fencepost_control.seed               # demo org/site/key/policy
uv run uvicorn fencepost_control.main:app --port 8000
# dashboard: PUBLIC_CONTROL_URL=http://localhost:8000 pnpm dev
```

With `FENCEPOST_OPEN_DASHBOARD=1` the compat API requires no auth and resolves
every call to the first active site (the seeded demo site); without it the
regular session/mgmt-token auth applies and the site comes from the caller's
orgs (optional `?site=<id>` to pick one). CORS is enabled for
`FENCEPOST_CORS_ORIGINS` with credentials.

Endpoints (all `GET` unless noted; `range` ∈ `1h|24h|7d|30d`):

- `/sites` — visible sites (`{id, name, domain}`)
- `/stats/overview?range=` — headline numbers + previous period + % deltas
- `/stats/verdicts?range=`, `/stats/classification?range=` — bucketed
  per-class series (current, and current+previous); classes are
  `human | verified_search | verified_ai_crawler | unverified_automation | unknown`,
  derived from family+verified+score in one documented function
  (`services/classification.py::classify_event`)
- `/stats/http?range=`, `/stats/routes?range=`, `/stats/scores?range=` —
  method/status/mode mix, per-route class mix, 20-bin score distribution
- `/stats/group-volumes` — requests/day per policy family group
- `/stats/geo?range=`, `/stats/asns?range=`, `/stats/ja4?range=` — metadata
  breakdowns (country, origin network with 16-point trend, TLS fingerprint)
- `/families`, `/families/recent` — per-family aggregates joined with the bot
  catalog and the current policy's action
- `/traffic?range=` — latest 60 sampled requests with sparkline + signals
- `/routes/observed` — observed route patterns by volume
- `/policy` (GET) / `/policy` (PUT) — the compiled PolicyDoc; PUT validates,
  compiles (same compiler as `POST /sites/{id}/policy/compile`), bumps the
  version and writes the audit log, so dashboard edits reach
  `GET /internal/v1/policies/{site}` for the decision API
- `/sdk/health`, `/sdk/status`, `POST /sdk/rotate-key`
- `/alerts/rules`, `/alerts/destinations`, `/alerts/events`
- `/billing`, `/org/members`, `/org/tokens`, `/org/settings`
- `/blocked?range=` — families the policy blocks/limits (ClickHouse counts
  joined with the compiled policy to explain why: family override, route rule
  or site default; demo fallback without ClickHouse) plus the allowlist;
  `POST /blocked/action {family, action: allow|block|limit|clear}` sets or
  clears `family_actions[family]` via the compiler (new version + audit log),
  which the decision API applies on its next 60 s policy refresh. Decision
  precedence: allowlist > family_actions > route rule > default.

Low-confidence flow: the hourly job
(`fencepost_control.services.jobs.run_hourly_tasks`, started alongside the
daily one by `FENCEPOST_ENABLE_SCHEDULER=1`) scans ClickHouse for unsure-band
events (score 20–60) on enforced traffic, and for each family×route group over
`FENCEPOST_LOWCONF_MIN` emails the org owner two one-click links
(`GET /actions/low-confidence?token=<itsdangerous-signed, 7-day expiry>`) that
block or allow the family through the same `family_actions` mechanism, and
records an `alert_events` row (kind `low_confidence`). Emails go through the
Emailer abstraction: with the default empty `FENCEPOST_RESEND_API_KEY` /
`FENCEPOST_ALERT_FROM` they are only logged to the console.

Weekly digest: `run_weekly_digest` (same scheduler loop) sends each org owner a
"Your week in bots" summary — the week's requests and automated share with
deltas, the top families, anything seen for the first time, and exactly one
recommendation (enforce after enough monitor data → an unsure family → a rising
unverified share → or "nothing needs your attention"). It fires only on
`FENCEPOST_DIGEST_WEEKDAY` (default `monday`, empty disables it) and writes a
`weekly_digest` alert_events row per site and ISO week, so re-runs never
double-send. Without ClickHouse the digest is skipped rather than guessed, and
delivery is gated exactly like the low-confidence mail.

Tracing: set `FENCEPOST_OTEL_ENDPOINT` and install the optional extra
(`uv sync --extra otel`) to export OTLP spans — FastAPI requests and httpx
calls are auto-instrumented, with explicit `clickhouse.query` spans on top.
Tracing never blocks a boot: a missing package or a broken exporter is logged
and the control plane starts anyway.

Anomaly detection and content-theft radar (hourly, alongside the
low-confidence scan). The job learns a baseline for every route, every bot
family and every route's block rate: the median and MAD of the same hour of
day over the last 14 days (all hours while a key has fewer than 7 such
samples; keys under 50 events in 14 days are ignored as noise). An hour is
flagged when its robust z-score is at least `FENCEPOST_ANOMALY_Z` (default 4)
**and** it moved by at least max(`FENCEPOST_ANOMALY_MIN_DELTA` (default 30),
50% of normal) requests — so 3 → 9 never alerts. Drops are reported only for
routes that usually see 100+ requests an hour, since a sudden drop can mean
the SDK stopped reporting. A family or route with no history serving 200+
requests in an hour is flagged as new (once the site has 24 h of history).
Owners get one bundled email per run (kind `anomaly`, never repeated within
6 h). The content-theft radar calls a route fresh when Fencepost recorded its
first request within the last 48 h — an approximation of "published", not the
same thing: pages that existed before install, or went 30 days (the event
retention) without a visit, look fresh too. It alerts (kind `content_theft`,
once per route, ever) when 3+ automated families or 2+ networks of
unverified automation fetch the route within 15 minutes of that first
request; humans and verified search engines never count.
`GET /api/v1/stats/most-scraped?range=1h|24h|7d|30d` ranks routes by automated
requests (families, top family, automated share). Like every alert email,
these only log to the console unless both `FENCEPOST_RESEND_API_KEY` and
`FENCEPOST_ALERT_FROM` are set.

Slack alerts: add a Slack destination to an alert rule (`{"type": "slack",
"url": "<incoming webhook>"}`). Alerts about a single bot family arrive as
Block Kit messages with **Block <family>**, **Allow <family>** and **Open in
Fencepost** buttons. With a plain incoming webhook, Block and Allow are signed
links (7 days) that open a confirmation page; confirming applies a site-wide
override (a new audited policy version, actor `slack-link`) — a GET never acts,
so link previews cannot trigger anything. For one-click buttons inside Slack,
create a Slack App with Interactivity, point its Request URL at
`https://<control-plane>/slack/interactions` and set
`FENCEPOST_SLACK_SIGNING_SECRET`. Every request's `X-Slack-Signature`
(HMAC-SHA256 over `v0:<timestamp>:<body>`) is checked and rejected after 5
minutes; the action applies only to the site and family signed into the
button, is recorded as `slack:<user id>`, and the message is updated in place.
No bot token is needed. Without the secret the endpoint returns 503.
`FENCEPOST_SLACK_RESPONSE_HOSTS` (default `hooks.slack.com`) limits where
message updates go. Nothing is sent to Slack unless a destination is
configured.

llms.txt: `GET /api/v1/sites/{id}/llms.txt` serves a managed
[llms.txt](https://llmstxt.org) as `text/markdown`, next to the generated
robots.txt. Owners and admins set title, summary and link sections with
`PUT /api/v1/sites/{id}/llms`. Fencepost appends an "Allowed for AI" section
built from the active policy — where AI search engines and agents are allowed
or blocked, what happens to training crawlers, per-crawler overrides — so the
file always matches what the decision API enforces.

Metrics: `GET /metrics` serves Prometheus exposition text —
`fencepost_decisions_total{site,name}` and `fencepost_blocked_total{site,name}`
from `usage_hourly`, `fencepost_sites_total`, `fencepost_events_ingested_total`
(last hour, omitted when ClickHouse is absent rather than reported as zero)
and process uptime. Results are cached for 30 s so frequent scrapes cannot
become a database load problem, and an unreachable ClickHouse degrades to the
Postgres-backed counters instead of failing the scrape. Point Grafana at it
directly.

Stats are aggregated from the ClickHouse `events` table (see
`infra/clickhouse/001_events.sql`) with parameterized HTTP queries. When
`FENCEPOST_CLICKHOUSE_URL` is unset or ClickHouse errors, every stats endpoint
serves deterministic demo payloads (`"demo": true` where the shape allows an
extra field) and never 500s.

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
