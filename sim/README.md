# Fencepost Simulation Lab

A self-contained docker-compose stack that exercises the whole product
end-to-end: a simulated fleet of crawlers and humans hits the Go decision API,
events land in ClickHouse, the FastAPI control plane serves them, and policies
set in the dashboard change live verdicts.

```
simulator ──POST /v1/decide──▶ decide (Go :8100→8080) ──events──▶ ClickHouse
    │                             │  ▲
    └──POST /v1/events────────────┘  └─entitlements/policies (60 s cache)
                                     │
browser ──:8080──▶ dashboard (nginx) ──/api/v1──▶ control (FastAPI :8000) ──▶ Postgres + ClickHouse
```

## Run it

```sh
cd sim
docker compose up --build        # or: make up
```

First build takes a few minutes (Go, uv/Python and pnpm images). When it's up:

1. Open **http://localhost:8080** — the dashboard, served against the real
   control plane at `http://localhost:8000` (baked in at build time).
2. Watch the simulator: `docker compose logs -f simulator` — one summary line
   every 10 s with sent counts and verdict counts per profile.
3. Change a policy in **Policies** (e.g. block `ai_training` on `/blog/*`,
   or flip the default mode to `enforce`) and compile it. The decision API
   refreshes per-site policies in the background with a **60 s cache**, so
   within about a minute the simulator's verdict mix shifts (e.g.
   `gptbot_verified:allow` → `gptbot_verified:block`) and the Traffic screen
   follows.

## Scenarios

| Scenario | What it sends |
|---|---|
| `mixed` (default) | ~half human browsers plus verified Googlebot/GPTBot/ClaudeBot/PerplexityBot, a GPTBot impersonator, Bytespider, raw tools (curl/requests/Scrapy), and a UA-rotating scraper |
| `bots_only` | only the bot profiles |
| `attack` | heavy burst (3× RPS) of GPTBot impersonator + UA rotator + raw tools |

Switch the running simulator:

```sh
SIM_SCENARIO=attack docker compose up -d --force-recreate simulator   # or: make attack
```

Knobs (compose env): `SIM_RPS` (default 8), `SIM_SCENARIO`, `SIM_DURATION`
(seconds; empty = forever), `SIM_PAY_FRACTION` (default 0.3: share of verified
GPTBot requests that send `crawler-max-price`, pay-per-crawl beta) and
`SIM_PAY_MAX_PRICE` (default `USD 0.01`). The header only matters once the site
policy charges `ai_training`; decide then writes `crawl_ledger` rows
(`infra/clickhouse/004_crawl_ledger.sql`) that `/monetize` shows.

## Lab fixtures

`fixtures/bots-with-ranges.json` is `packages/bots/bots.json` with `ip_ranges`
filled from **RFC 5737 TEST-NET documentation blocks** (lab only):
OpenAI `203.0.113.0/26`, Anthropic `203.0.113.64/26`, Perplexity
`203.0.113.128/26`, Googlebot `198.51.100.0/25`, Bingbot `198.51.100.128/26`,
Applebot `192.0.2.0/26`. That lets the lab prove all three identity paths:
verified (IP inside range), spoofed (GPTBot UA from a Hetzner-style
`95.216.0.0/16` IP → score ≥95), and unverifiable (Bytespider: no ranges).

## Ports

| Service | URL | Notes |
|---|---|---|
| dashboard | http://localhost:8080 | static SvelteKit SPA behind nginx |
| control | http://localhost:8000 | FastAPI; `/docs` for OpenAPI |
| decide | http://localhost:8100 | Go decision API (container :8080) |
| jaeger | http://localhost:16686 | trace UI |
| scorer | http://localhost:9100 | `/healthz`, `/metrics` |
| redpanda | localhost:19092 | Kafka API for `rpk` from the host |
| postgres / redis / clickhouse | not published | reach via `docker compose exec` |

## Poking it by hand

```sh
# license + a decide call (verified GPTBot from the fixture range)
JWT=$(curl -s -H 'Authorization: Bearer fp_test_dev' localhost:8100/v1/license | python3 -c 'import sys,json;print(json.load(sys.stdin)["jwt"])')
curl -s -H "Authorization: Bearer $JWT" localhost:8100/v1/decide -d '{
  "site":"sim","rid":"r1","ip":"203.0.113.9","method":"GET","path":"/blog/x",
  "ua":"GPTBot/1.2","hdr":[["accept","*/*"]],"ja4":"","tok":null}'

# rows in ClickHouse
docker compose exec clickhouse clickhouse-client -u fp --password fencepost \
  -q 'SELECT verdict, family, count() FROM events GROUP BY verdict, family ORDER BY 3 DESC'
```

## Event pipeline

Events do not go straight into ClickHouse here. The decision API runs with
`EVENTS_SINK=kafka` and publishes every sampled request to the Redpanda topic
`fencepost.events`; the **scorer** consumes that topic, batches the inserts
into ClickHouse, and maintains the shared-reputation keys the decision API
reads back as its layer-5 signal:

```
decide ──publish──► redpanda ──consume──► scorer ──┬──► clickhouse (events)
   ▲                                               │
   └────────────── reads fp:rep:* ◄── redis ◄───────┘
```

Reputation is aggregate-only (per /24 or /48 prefix, ASN and JA4), decays with
a ~2 h half-life and expires after 6 h.

Inspect it:

```sh
# what is on the topic
docker compose exec redpanda rpk topic consume fencepost.events --num 3

# what the scorer is doing (consumed / inserted / reputation keys written)
docker compose logs -f scorer

# the reputation the decision API reads
docker compose exec redis redis-cli --scan --pattern 'fp:rep:*' | head
docker compose exec redis redis-cli GET 'fp:rep:asn:24940'
```

Expect low scores for residential networks and higher ones for datacenter
ASNs and rotating fingerprints. To go back to direct inserts, set
`EVENTS_SINK=clickhouse` on the `decide` service and the scorer idles.

## Observability

The lab ships a Jaeger all-in-one for traces and exposes Prometheus metrics
from the services that have them:

| What | Where |
|---|---|
| Traces UI | http://localhost:16686 (service `fencepost-control`) |
| Control-plane metrics | http://localhost:8000/metrics |
| Scorer metrics + health | http://localhost:9100/metrics, `/healthz` |

```sh
# counters the control plane publishes (per-site decisions and blocks, sites,
# events ingested in the last hour, uptime)
curl -s localhost:8000/metrics | grep -v '^#'

# the scorer's own pipeline counters
curl -s localhost:9100/metrics | grep -v '^#'
```

Spans worth looking for in Jaeger: the FastAPI request spans for
`/api/v1/...`, with nested `clickhouse.query` spans showing what each
dashboard screen actually costs. Tracing only initialises when
`FENCEPOST_OTEL_ENDPOINT` is set (the compose file sets it); the control
image must be built with the optional `otel` extra, and without it the app
logs a warning and runs untraced rather than failing.

**Pending — decision API.** `services/decide` is not instrumented yet. When it
is, it should take `OTEL_EXPORTER_OTLP_ENDPOINT` with
`service.name=fencepost-decide` and emit: `decide.evaluate` (attributes
`family`, `verdict`, `score`, `fastpath`), `license.verify` and
`tables.reload`. Its hot path is sub-millisecond, so sampling should be well
below 1.0 in production.

## Teardown

```sh
docker compose down -v           # or: make down (removes volumes too)
make clean                       # also removes the locally built images
```

## Troubleshooting

- **ClickHouse init**: the schema is applied by
  `clickhouse/init-schema.sh` (mounted into `/docker-entrypoint-initdb.d/`),
  which runs every `infra/clickhouse/NNN_*.sql` migration in order (all
  idempotent; `002_referer.sql` adds `referer_host` + `sample_rate`,
  `003_hourly_weighted.sql` makes the `events_hourly` rollup sum
  `sample_rate`) with
  `--database fencepost` and creates the SQL user `fp` (default database
  `fencepost`) that decide/control connect as. It re-runs on every boot, so an
  existing lab volume picks up new columns on restart; `make migrate` applies
  them to a running lab. The clickhouse healthcheck only goes green once
  `fencepost.events` exists with the 002 columns; check
  `docker compose logs clickhouse | grep simlab-init` if it stays unhealthy.
- **Seed**: the control container runs alembic + `python -m
  fencepost_control.seed` on every start (idempotent). It creates the demo
  org/site and the API key `fp_test_dev`. If `/v1/license` returns 401, check
  `docker compose logs control` for the seed line.
- **CORS / demo data**: the dashboard calls `http://localhost:8000/api/v1/*`
  from the browser. The control plane must be started with
  `FENCEPOST_OPEN_DASHBOARD=1` and `FENCEPOST_CORS_ORIGINS=http://localhost:8080`
  (already set in the compose file). If the dashboard-compat API (stats
  endpoints + CORS) isn't merged into `apps/control` yet, browser calls fail
  and the dashboard silently falls back to its built-in mock data — the
  simulator ↔ decide ↔ ClickHouse loop still runs for real.
- **Simulator shows errors**: it never crashes; it retries the license and
  decide calls with backoff. `docker compose logs decide` usually explains it
  (e.g. control not seeded yet).
