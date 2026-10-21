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
browser ──:8080──▶ dashboard (nginx) ──/_control/api/v1──▶ control (FastAPI :8000) ──▶ Postgres + ClickHouse
```

## Run it

```sh
cd sim
docker compose up --build        # or: make up
```

First build takes a few minutes (Go, uv/Python and pnpm images). When it's up:

1. Open **http://app.localhost:8080** — the dashboard, against the real
   control plane. The website is **http://localhost:8080**; as in production
   (`fencepost.dev` / `app.fencepost.dev`) one build serves both hosts and
   sends each page to its own (`apps/dashboard/README.md`, "Two hosts").
   The browser reaches the control plane same-origin through nginx
   (`/_control/*` → `control:8000`), so the session cookie is first-party on
   `app.localhost`. Sign in as the first address of `FENCEPOST_ADMIN_EMAILS`
   (the lab org's owner) or sign up a new account. `*.localhost` resolves to loopback in
   Chrome, Firefox and (macOS 15) Safari; otherwise add `127.0.0.1
   app.localhost` to `/etc/hosts`.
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
| dashboard | http://app.localhost:8080 (product), http://localhost:8080 (website) | static SvelteKit SPA behind nginx; `/_control/*` → control |
| control | http://localhost:8000 | FastAPI; `/docs` for OpenAPI |
| decide | http://localhost:8100 | Go decision API (container :8080) |
| testbed | http://localhost:8090 | install testbed (`apps/testbed`): the real Node SDK as Next.js middleware against decide + control with the Demo Site key; console, simulated visitors, `/troubleshoot` |
| jaeger | http://localhost:16686 | trace UI |
| scorer | http://localhost:9100 | `/healthz`, `/metrics` |
| redpanda | localhost:19092 | Kafka API for `rpk` from the host |
| postgres / redis / clickhouse / clickhouse-us | not published | reach via `docker compose exec` |

Every published port binds to 127.0.0.1 only: the lab shows sign-in links as
a button and seeds a fixed management token, so it must not be reachable
from the network. The stores use production-shaped credentials with lab
values: Redis requires the password `fencepost` (`redis-cli` inside the
container authenticates through `REDISCLI_AUTH`), the control plane reads
ClickHouse as `fp` / `fencepost`, decide and the scorer insert as
`fp_ingest` / `fencepost-ingest`.

## Install testbed

`testbed` is a Next.js site running `@fencepost/node/next` for real against
the lab (key `fp_test_dev`, `FENCEPOST_API=http://decide:8080`,
`FENCEPOST_CONTROL_URL=http://control:8000`). Open http://localhost:8090:
the status lights say whether the SDK is licensed and reaches decide and
control, the table shows the last 50 decisions, and the buttons send
realistic visitors (browser, GPTBot from the OpenAI fixture range, spoofed
GPTBot, python-requests, a 50-request burst, a honeypot hit, …) from the
server to itself. `/troubleshoot` runs the checklist, including an event
round trip through decide, Redpanda, the scorer, ClickHouse and the control
plane's traffic API; that needs a management token, which the control plane
seeds from `FENCEPOST_SEED_MGMT_TOKEN` (`SIM_MGMT_TOKEN`, default
`fpm_simlab_testbed_token_0000000000000000`; dev/test environments only).
Flip `/blog/*` between monitor and enforce in the dashboard and press the
GPTBot button again to watch the 403 appear and disappear. Details and the
"what each light means" table: `apps/testbed/README.md`.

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

Reputation is aggregate-only (per /24 or /48 prefix and JA4), decays with
a ~2 h half-life and expires after 6 h. It is built only from decide's own
per-decision evidence (messages with the `fp-kind: evidence` header), never
from the event rows the simulator posts. Production needs 3 distinct sites to
agree before an identifier gets a reputation; the lab has one site, so its
scorers run with `REP_MIN_SITES=1`.

Inspect it:

```sh
# what is on the topic
docker compose exec redpanda rpk topic consume fencepost.events --num 3

# what the scorer is doing (consumed / inserted / reputation keys written)
docker compose logs -f scorer

# the reputation the decision API reads
docker compose exec redis redis-cli --scan --pattern 'fp:rep:*' | head
docker compose exec redis redis-cli GET 'fp:rep:ip:203.0.113.0/24'
```

Expect low scores for residential networks and higher ones for datacenter
prefixes and raw-tool fingerprints. To go back to direct inserts, set
`EVENTS_SINK=clickhouse` on the `decide` service and the scorer idles.

## Data regions

The lab runs two data regions so residency can be checked end to end:

| | eu (default) | us |
|---|---|---|
| ClickHouse | `clickhouse` | `clickhouse-us` |
| Kafka topic | `fencepost.events` | `fencepost.events.us` |
| scorer | `scorer` | `scorer-us` (`REGION=us`) |
| reputation | Redis db 0 | Redis db 1 |

The site's region comes from the control plane (`Site.data_region`). Decide
signs it into the site's license and routes each event batch to that region's
topic (`KAFKA_TOPIC_US`, `CLICKHOUSE_URL_US`, `REPUTATION_REDIS_URL_US` on the
`decide` service). Control reads each site only from its region's ClickHouse
(`FENCEPOST_CLICKHOUSE_URL_US`). Without the `_US` settings, us events are
dropped (decide logs `no sink configured for data region`), never written to
the eu store.

Create a us site in the demo org, send it a few events, and check both stores:

```sh
# 1. log in as the lab org's owner (the first FENCEPOST_ADMIN_EMAILS address;
#    the magic link is in the control log while no Resend key is set)
curl -s -c /tmp/fp.jar localhost:8000/auth/magic-link -H 'content-type: application/json' \
  -d "{\"email\":\"$LAB_OWNER\"}" >/dev/null
TOKEN=$(docker compose logs control | grep -o 'token=[^ ]*' | tail -1 | cut -d= -f2)
curl -s -b /tmp/fp.jar -c /tmp/fp.jar -H 'Content-Type: application/json' \
  -d "{\"token\":\"$TOKEN\"}" localhost:8000/auth/verify >/dev/null
ORG=$(curl -s -b /tmp/fp.jar localhost:8000/api/v1/orgs | python3 -c 'import sys,json;print([o["id"] for o in json.load(sys.stdin) if o["name"]=="Demo Org"][0])')

# 2. a us site and its key
SITE=$(curl -s -b /tmp/fp.jar localhost:8000/api/v1/orgs/$ORG/sites -H 'content-type: application/json' \
  -d '{"name":"Demo US","domains":["us.demo.fencepost.dev"],"data_region":"us"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
KEY=$(curl -s -b /tmp/fp.jar -X POST localhost:8000/api/v1/sites/$SITE/keys -H 'content-type: application/json' \
  -d '{"type":"test"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["secret"])')

# 3. license (carries "region":"us") + an SDK-shaped event batch
JWT=$(curl -s -H "Authorization: Bearer $KEY" localhost:8100/v1/license | python3 -c 'import sys,json;print(json.load(sys.stdin)["jwt"])')
curl -s -o /dev/null -w '%{http_code}\n' -H "Authorization: Bearer $JWT" localhost:8100/v1/events -d '{"events":[
  {"rid":"us-1","ts":'$(date +%s000)',"ip":"203.0.113.9","ua":"GPTBot/1.2","path":"/a","method":"GET","verdict":"allow","mode":"monitor","source":"api"}]}'

# 4. only the us store has it
for ch in clickhouse clickhouse-us; do
  docker compose exec $ch clickhouse-client -u fp --password fencepost \
    -q "SELECT '$ch', count() FROM events WHERE site_id = '$SITE'"
done
```

A site's region can change only until its key is first used or anything is
stored for it (`GET /api/v1/site/region` says which); moving existing history
between regions is not supported.

## Observability

The lab ships a Jaeger all-in-one for traces and exposes Prometheus metrics
from the services that have them:

| What | Where |
|---|---|
| Traces UI | http://localhost:16686 (services `fencepost-control`, `fencepost-decide`) |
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

**Decision API traces.** `services/decide` exports to the same Jaeger as
service `fencepost-decide` (compose sets `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318`
and `OTEL_TRACES_SAMPLER_ARG=0.2`). Spans:

| Span | When | Attributes |
|---|---|---|
| `decide.evaluate` | root of every sampled `POST /v1/decide` (child of an incoming W3C `traceparent` if the caller sends one) | `site`, `family`, `verdict`, `score`, `verified`, `fastpath` (always `false`: the SDK fast path never calls decide), `mode`, `reason`, `status`, `challenge_required`, `charge.outcome` (`charged` / `payment_required` / `would_charge` / `unverified`, empty when no charge rule applied) |
| `license.verify` | child of `decide.evaluate` (JWT check, `license.method=jwt`), and a root for `GET /v1/license` (secret key → entitlement via the control plane, `license.method=key`) | `outcome` (`ok` / `missing` / `invalid` / `suspended` / `upstream_error`), `site`, `plan`, `tables` |
| `tables.reload` | bot-table reload on SIGHUP or file change | `trigger`, `path`, `previous_version`, `version`, `families`, `search_engines`, `outcome` |
| `events.ship` | each flushed event batch (request events and the `crawl_ledger` sink) | `batch.size`, `sink` (`clickhouse` / `kafka` / `both` / `memory`), `table` |

Sampling is parent-based with the root ratio from `OTEL_TRACES_SAMPLER_ARG`
(default **0.01** outside the lab: a decision costs ~15 µs in-process and a
recorded span a few µs more, so 1 % keeps the overhead near 1 % while still
giving a usable latency/verdict picture). `tables.reload` and the root
`license.verify` are rare and always recorded. With the endpoint unset nothing
is set up at all — the router is built without the span middleware and the
hot path pays one nil check. Setup problems (e.g. a malformed endpoint) are
logged and decide runs untraced; export runs in the background with a bounded,
dropping queue, so a dead collector never slows or fails a decision.

```sh
curl -s localhost:16686/api/services                         # lists fencepost-decide
curl -s 'localhost:16686/api/traces?service=fencepost-decide&operation=decide.evaluate&limit=3'
```

## Teardown

```sh
docker compose down -v           # or: make down (removes volumes too)
make clean                       # also removes the locally built images
```

## Troubleshooting

- **ClickHouse init**: the schema is applied by
  `infra/clickhouse/init-schema.sh` (mounted into `/docker-entrypoint-initdb.d/`),
  which runs every `infra/clickhouse/NNN_*.sql` migration in order (all
  idempotent; `002_referer.sql` adds `referer_host` + `sample_rate`,
  `003_hourly_weighted.sql` makes the `events_hourly` rollup sum
  `sample_rate`, `005_charged.sql` adds the pay-per-crawl `charged` flag,
  `007_crawl_receipts.sql` the ledger's `receipt_id` / `signed` / `currency`) with
  `--database fencepost` and creates the SQL users `fp` (control: SELECT +
  ALTER DELETE) and `fp_ingest` (decide and the scorer: INSERT, plus SELECT on the
  `events` columns the `events_hourly` view reads), both
  with default database `fencepost`. It re-runs on every boot, so an
  existing lab volume picks up new columns on restart; `make migrate` applies
  them to a running lab. The clickhouse healthcheck only goes green once
  `fencepost.events` exists with the 002 columns; check
  `docker compose logs clickhouse | grep clickhouse-init` if it stays unhealthy.
- **Seed**: the control container runs alembic + `python -m
  fencepost_control.seed` on every start (idempotent). It creates the demo
  lab org/site and the API key `fp_test_dev` for the simulator. There is no
  demo login: the org's owner is the first address of `FENCEPOST_ADMIN_EMAILS`
  in `apps/control/.env` (read through `env_file`); without one the org has
  no owner until you add it and re-run the seed. If `/v1/license` returns
  401, check `docker compose logs control` for the seed line.
- **Sign-in / CORS**: the dashboard calls `/_control/*` on its own host,
  proxied to the control plane by `sim/nginx.conf`. The lab signs in for real
  (there is no open mode any more): without a Resend key in
  `apps/control/.env` the sign-in link appears as a dev-only button, with one
  it is emailed. `FENCEPOST_DASHBOARD_URL=http://app.localhost:8080` and
  `FENCEPOST_SITE_URL=http://localhost:8080` are both CORS/CSRF origins
  (set in the compose file). A failing data call shows a retry banner in the
  dashboard, never mock data.
- **Simulator shows errors**: it never crashes; it retries the license and
  decide calls with backoff. `docker compose logs decide` usually explains it
  (e.g. control not seeded yet).
