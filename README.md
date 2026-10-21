# Fencepost

Dev-first AI scraper filtering for small teams. Fencepost is a hosted service plus thin
SDKs that lets a small engineering team see and control which AI crawlers and scrapers
hit their backend — one package install, no DNS change.

Every request is scored server-side, a verdict comes back in a few milliseconds, and the
customer decides per bot family whether to **allow**, **rate-limit**, **serve-cached**,
**tarpit**, or **block**. Monitor-first, fail-open, verified search engines always allowed.

> Built from `Fencepost_Build_Plan.pdf` (v1.0, 14 Oct 2026). See [TODO.md](TODO.md) for
> build progress.

## Monorepo layout

| Path                                          | Component                                                                                                                                                                                | Stack                                          |
| --------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------- |
| [`apps/dashboard`](apps/dashboard/)           | Customer dashboard (Overview, Traffic, Bots, Policies, Install, Alerts, Billing, Settings)                                                                                               | SvelteKit + TypeScript + Tailwind              |
| [`apps/control`](apps/control/)               | Control plane: tenants, sites, keys, policies, license tokens, billing, management API                                                                                                   | FastAPI + SQLAlchemy 2 + Pydantic v2 + Alembic |
| [`services/decide`](services/decide/)         | Hot-path decision API (`POST /v1/decide`), p99 < 10 ms, regional PoPs                                                                                                                    | Go 1.26 + chi                                  |
| [`packages/sdk-node`](packages/sdk-node/)     | `@fencepost/node` + `@fencepost/next` middleware SDK                                                                                                                                     | TypeScript                                     |
| [`packages/sdk-python`](packages/sdk-python/) | `fencepost` ASGI middleware SDK (FastAPI, Starlette, Django ASGI)                                                                                                                        | Python                                         |
| [`packages/bots`](packages/bots/)             | Versioned AI crawler family list (~40 operators) + daily updater                                                                                                                         | JSON + Python                                  |
| [`apps/testbed`](apps/testbed/)               | Install testbed: a Next.js site with the middleware installed that shows every step of a decision live (status lights, last 50 decisions, simulated visitors, troubleshooting checklist) | Next.js + TypeScript                           |
| [`tests/e2e`](tests/e2e/)                     | Playwright browser tests: dashboard + marketing against a real control plane (SQLite, FakeStripe, no Docker)                                                                             | Playwright + TypeScript                        |
| [`infra`](infra/)                             | Local dev stack: Postgres, Redis, ClickHouse, Redpanda; the production ClickHouse image                                                                                                  | Docker Compose                                 |
| [`deploy/coolify`](deploy/coolify/)           | Production stack for Coolify on Hetzner — guide: [docs/deploy/coolify.md](docs/deploy/coolify.md) (German)                                                                               | Docker Compose                                 |
| [`docs`](docs/)                               | Build plan, architecture decision records                                                                                                                                                | —                                              |

## Architecture (three planes)

```
Customer app ──SDK middleware──► Decision API (Go, regional PoP)   ← policy sync ─ Control plane (FastAPI)
      │           fast-path:        rules + score, p99 < 10ms            │          tenants · keys · policies
      │           cached UA/IP      local caches, Redis counters         │          billing · license tokens
      ▼           tables                    │ async                      ▼          Postgres + Stripe
Visitor/crawler                      Event stream (Redpanda)      Dashboard (SvelteKit)
                                            │                            ▲
                                     Scorer / reputation ──► ClickHouse ─┘
```

Only the decision call sits in the customer's request path, and the SDK fast-path skips
it entirely for ~60–70 % of bot traffic. The SDK **never raises** on the request path:
on timeout (25 ms) or error it fails open.

## Plans

Request volume plus feature gating (GTM strategy, 2026-10). One module holds
every number and the feature matrix: `apps/control/src/fencepost_control/services/plans.py`
(details and rationale: [apps/control/README.md](apps/control/README.md#plans)).

| Plan    | Price / month | Requests / month | What it adds                                                           |
| ------- | ------------- | ---------------- | ---------------------------------------------------------------------- |
| Free    | €0            | 50,000           | monitor mode only (nothing enforced), standard catalog, 1 site         |
| Starter | €29           | 500,000          | enforcement, GA4/Plausible bot-filter exports, email + Slack alerts    |
| Growth  | €149          | 5,000,000        | pay-per-crawl (beta), benchmarks + industry recommendations            |
| Agency  | from €399     | from 15,000,000  | multi-tenant portfolio, white-label reports, SLA, dedicated EU compute |

Overage €12 per additional 1M requests, pro-rated, fail-open (never a cutoff;
an optional spend cap is the only stop). Pay-per-crawl commission 15 % of
settled tolls (settlement not live). New orgs get a 14-day Growth trial
without a card.

## Local development

```sh
# Infra (Postgres 16, Redis 7, ClickHouse, Redpanda)
docker compose -f infra/docker-compose.dev.yml up -d

# Control plane
# (the control plane defaults to production rules; local runs say dev)
cd apps/control && uv sync && FENCEPOST_ENVIRONMENT=dev uv run uvicorn fencepost_control.main:app --reload --port 8000
# or both at once, website/product/admin on their own hosts: pnpm dev:split

# Decision API
cd services/decide && go run ./cmd/decide

# Dashboard
pnpm install && pnpm --filter dashboard dev

# End-to-end browser tests (starts its own control planes + dashboard)
pnpm --filter e2e browsers && pnpm --filter e2e e2e
```

## Production

One Coolify "Docker Compose" resource on a Hetzner server runs the whole stack
(`deploy/coolify/docker-compose.yml`): Postgres, Redis, ClickHouse, Redpanda,
scorer, control plane, decision API and the dashboard behind Coolify's Traefik.
The step-by-step guide — hostnames, secrets, first account, first site and key,
backups, updates, monitoring — is [docs/deploy/coolify.md](docs/deploy/coolify.md).
Version tags build the images for GHCR (`.github/workflows/images.yml`).

## Principles

- **Fail-open always.** A Fencepost outage can never take a customer's site down.
- **Paid-only by design.** The SDKs are open shells; tables, weights, reputation and
  policy are all served server-side against a signed, short-lived license JWT.
- **EU data handling.** IPs truncated after 7 days, UA stored hashed, 30-day raw retention.
- **Monitor-first.** Every new site spends its first 7 days in monitor mode.
