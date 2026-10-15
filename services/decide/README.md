# services/decide — Fencepost Decision API

The hot-path service of Fencepost. SDKs in customer apps POST a compact
feature set per request; this service scores it 0–100 with layered evidence,
applies the site's policy and returns a verdict in-memory — no database on
the request path, fail-open on any internal error.

## Run

```sh
make build        # -> bin/decide
make run          # go run ./cmd/decide (listens on :8080)
make test         # go test ./...
make vet          # go vet ./...
```

Quick round trip:

```sh
./bin/decide &
JWT=$(curl -s -H "Authorization: Bearer fp_test_dev" localhost:8080/v1/license | jq -r .jwt)
curl -s -H "Authorization: Bearer $JWT" localhost:8080/v1/decide -d '{
  "site":"site_dev","rid":"01J...","ip":"20.171.206.9","method":"GET",
  "path":"/blog/x","ua":"GPTBot/1.1","hdr":[["accept","*/*"]],"ja4":null,"tok":null}'
# {"verdict":"block","score":90,"family":"openai:gptbot","verified":true,
#  "ttl":60,"reason":"policy:route:/blog/*:ai_training","status":403,"mode":"enforce"}
```

## Endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /v1/decide` | Bearer license JWT | Score a request, return verdict (Appendix B contract) |
| `GET /v1/license` | Bearer secret key (`fp_live_…`/`fp_test_…`) | Issue a 24 h HS256 license JWT → `{"jwt":"...","tables":"v..."}` |
| `GET /v1/tables/{version}` | Bearer license JWT | Gzipped bot-family tables JSON (current snapshot; `X-Fencepost-Tables` header carries the served version) |
| `POST /v1/events` | Bearer license JWT | Fire-and-forget event batch → 202 (ClickHouse async insert or in-memory ring) |
| `GET /healthz` | none | Liveness |

`/v1/decide` response: `verdict` ∈ allow/limit/cache/tarpit/block, `score`
0–100, `family` (`operator:botname`, `spoofed:<claimed>` or `unknown`),
`verified`, `ttl` (verdict cache seconds), `reason`, `status` (HTTP status the
SDK should return: allow/cache/tarpit 200, limit 429, block 403), and `mode`
(`monitor`: SDK records the verdict but passes the request through, status is
forced to 200; `enforce`: SDK acts on it).

## Environment

| Var | Default | Meaning |
|---|---|---|
| `ADDR` | `:8080` | Listen address |
| `FENCEPOST_JWT_SECRET` | `dev-secret-change-me` | HS256 secret for license JWTs |
| `CONTROL_URL` | unset | Control plane base URL. Unset → dev mode: keys `fp_test_dev`/`fp_live_dev` map to `site_dev` (plan growth), policies are embedded defaults |
| `INTERNAL_TOKEN` | `dev-internal-token` | `X-Internal-Token` header for control-plane calls |
| `BOTS_FILE` | unset | Explicit bot-tables JSON path; else `../../packages/bots/bots.json` if present, else the embedded fixture |
| `REDIS_URL` | unset | Redis for rate counters + metering; unset → in-memory sliding window |
| `CLICKHOUSE_URL` | unset | ClickHouse HTTP endpoint for event inserts (`events` table, JSONEachRow, async); unset → in-memory ring + count logging |
### Client challenge (opt-in)

A site policy may carry:

```json
"challenge": { "enabled": true, "difficulty": 16, "routes": ["/blog/*"] }
```

Absent — the default — means no visitor is ever challenged. When enabled and
a request on a matching route scores in the unsure band (20-60), the decide
response adds `challenge_required: true`, a `challenge` token and
`challenge_difficulty`. The SDK then serves a small proof-of-work page on HTML
routes only; API calls and assets always pass through.

The token is `base64url(payload).base64url(hmac)` over
`site|network|issued|expiry|difficulty|nonce`, signed with the service secret
under a separate purpose string so it can never be confused with a license
JWT. It is bound to the source /24 (or /48) and expires after 30 minutes. The
proof is a suffix where `sha256(nonce + ":" + suffix)` starts with `difficulty`
zero bits — about a few milliseconds of browser CPU at 16. A solved token
subtracts 30 from the automation score; an invalid or expired one is treated
as no token at all, never as a block.

| `EVENTS_SINK` | `clickhouse` | Where request events go: `clickhouse` (direct insert), `kafka` (publish only — the scorer owns the insert and builds shared reputation), or `both` (mirror, for migrating between them) |
| `KAFKA_BROKERS` | unset | Comma-separated Redpanda/Kafka brokers; required for the `kafka` and `both` sinks |
| `KAFKA_TOPIC` | `fencepost.events` | Topic the event rows are published to |
| `LOG_LEVEL` | `info` | `debug` enables per-request logs |

## Scoring (plan §5, layers by cost)

1. **Declared identity** — UA token match against the bot-family tables
   (longest token wins). Family with published ranges + IP inside → verified
   (score 90). IP outside published ranges → **impersonator**, score ≥ 95,
   family `spoofed:<claimed>`. No published ranges → claim taken at face
   value (75, unverified) — this also applies to search engines whose
   `ip_ranges` are empty in the tables (unverifiable ≠ spoofed). Verified
   search engines map to policy group `search_engine` (default allow).
2. **Network** — datacenter CIDR seed list (a few AWS/GCP/Azure/Hetzner/DO
   ranges only — a seed, replaced in production by the table publisher) +25;
   raw tool UAs (python-requests, curl, Go-http-client, Scrapy, …) +50;
   missing Accept-Language/Accept/Referer +10/+8/+5.
3. **Behaviour** — per-IP sliding-window rate (Redis or memory): ≥30/min +10,
   ≥120/min +20.

Bands: 0–20 human · 20–60 unsure · 60–85 likely automation · 85–100
confirmed. Family stays `unknown` below 60 without a declared identity.

Policy groups: purpose training→`ai_training`, search→`ai_search`,
agent→`ai_agent`; search engines→`search_engine`; raw tools / spoofed /
high-score unknowns→`unverified_automation`; everything else→`unknown`.
Route patterns support a trailing `/*` wildcard; first matching route wins.
Per-site policies come from `{CONTROL_URL}/internal/v1/policies/{site}`
(cached 60 s, refreshed in the background — the hot path never waits) with an
embedded default: monitor mode everywhere, `/blog/*` enforced against
AI-training crawlers.

## Operational notes

- **Fail-open**: panics and internal errors on `/v1/decide` return
  `{"verdict":"allow","reason":"error:..."}` with HTTP 200.
- **Hot reload**: `kill -HUP <pid>` or a changed mtime (polled every 60 s)
  reloads the bot tables file; a broken file never replaces a good snapshot.
- **Metering**: per-site decision counters flush to the log (and Redis
  `fp:meter:<site>:<hour>` when available) every minute.
- **Graceful shutdown**: SIGINT/SIGTERM drains HTTP, flushes events and
  metering.

## Docker

```sh
docker build -t fencepost/decide .
docker run -p 8080:8080 fencepost/decide
```
