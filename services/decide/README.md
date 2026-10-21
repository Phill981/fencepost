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
| `GET /v1/license` | Bearer secret key (`fp_live_…`/`fp_test_…`) | Issue a 24 h HS256 license JWT → `{"jwt":"...","tables":"v..."}`; 429 when rate limited (see [License endpoint](#license-endpoint-and-revocation)) |
| `GET /v1/tables/{version}` | Bearer license JWT | Gzipped bot-family tables JSON (current snapshot; `X-Fencepost-Tables` header carries the served version) |
| `POST /v1/heartbeat` | Bearer license JWT | SDK keep-alive → 204, no body; only marks the site as seen (see [SDK heartbeats](#operational-notes)) |
| `POST /v1/events` | Bearer license JWT | Fire-and-forget event batch → 202 (413 over 5000 rows, 429 over the per-site budget), stored in the site's data region (license `region` claim), routed by `EVENTS_SINK`; every row is normalised first (see [Event ingestion](#event-ingestion-post-v1events)). Never feeds shared reputation |
| `GET /healthz` | none | Liveness → `{"ok":true}`. The only route that sends `Access-Control-Allow-Origin: *`, so a browser status page can poll it; it carries no data and takes no credentials. Not request-logged |

No other route sends CORS headers: SDKs call decide server-to-server, never
from a browser.

`/v1/decide` response: `verdict` ∈ allow/limit/cache/tarpit/block (never
anything else, pay-per-crawl included — see below), `score`
0–100, `family` (`operator:botname`, `spoofed:<claimed>` or `unknown`),
`verified`, `ttl` (verdict cache seconds), `reason`, `status` (HTTP status the
SDK should return: allow/cache/tarpit 200, limit 429, block 403, a
pay-per-crawl payment demand 402), and `mode`
(`monitor`: SDK records the verdict but passes the request through, status is
forced to 200; `enforce`: SDK acts on it).

## Environment

| Var | Default | Meaning |
|---|---|---|
| `ADDR` | `:8080` | Listen address |
| `FENCEPOST_JWT_SECRET` | `dev-secret-change-me` | HS256 secret for license JWTs |
| `CONTROL_URL` | unset | Control plane base URL. Unset → dev mode: keys `fp_test_dev`/`fp_live_dev` map to `site_dev` (plan growth), policies are embedded defaults |
| `INTERNAL_TOKEN` | `dev-internal-token` | `X-Internal-Token` header for control-plane calls (the secret key being validated goes in `X-Fencepost-Key`, never in the URL) |
| `BOTS_FILE` | unset | Explicit bot-tables JSON path; else `../../packages/bots/bots.json` if present, else the embedded fixture |
| `REDIS_URL` | unset | Redis for rate counters, behaviour and JA4 state, metering, and the read-only shared reputation keys; unset → in-memory state and no reputation layer |
| `CLICKHOUSE_URL` | unset | ClickHouse HTTP endpoint for event inserts (`events` table, JSONEachRow, async) and pay-per-crawl ledger rows (`crawl_ledger`, always direct, never Kafka); unset → in-memory ring + count logging |
| `WBA_EXTRA_ORIGINS` | unset | Extra Web Bot Auth key-directory origins, comma-separated: `https://origin` (verifies as family `wba:<host>`, purpose agent) or `https://origin=family_id` |
| `WBA_DISABLED` | unset | Any value switches Web Bot Auth verification off |
| `EVENTS_SINK` | `clickhouse` | Where request events go: `clickhouse` (direct insert), `kafka` (publish only — the scorer owns the insert and builds shared reputation), or `both` (mirror, for migrating between them). Unrecognised values fall back to `clickhouse`; `kafka`/`both` without `KAFKA_BROKERS` behave like `clickhouse` |
| `KAFKA_BROKERS` | unset | Comma-separated Redpanda/Kafka brokers; required for the `kafka` and `both` sinks |
| `KAFKA_TOPIC` | `fencepost.events` | Topic the event rows are published to |
| `CLICKHOUSE_URL_EU` / `CLICKHOUSE_URL_US` | unset | Per-region ClickHouse (events + `crawl_ledger`). `_EU` falls back to `CLICKHOUSE_URL`; `_US` has no fallback. See [Data residency](#data-residency-regions) |
| `KAFKA_TOPIC_EU` / `KAFKA_TOPIC_US` | eu: `KAFKA_TOPIC` | Per-region topic (one scorer per region consumes it); `_US` has no fallback |
| `KAFKA_BROKERS_EU` / `KAFKA_BROKERS_US` | `KAFKA_BROKERS` | Per-region brokers; `_US` falls back to `KAFKA_BROKERS` only when `KAFKA_TOPIC_US` is set |
| `EVENTS_SINK_EU` / `EVENTS_SINK_US` | `EVENTS_SINK` | Per-region destination; a us region with only a topic is forced to `kafka` |
| `REPUTATION_REDIS_URL_EU` / `REPUTATION_REDIS_URL_US` | eu: `REDIS_URL` | Redis holding that region's `fp:rep:*` keys (written by that region's scorer). A us site without `_US` has no reputation layer |
| `REDIS_HOT_PATH_TIMEOUT` | `10ms` | Redis budget of one decision (Go duration), shared by the rate counter and the concurrent layer 4-5 lookups. A detector that has not answered by then adds no signal. Invalid or ≤ 0 → default. See [Hot path and Redis](#hot-path-and-redis) |
| `LOG_LEVEL` | `info` | `debug` enables per-request logs |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | unset | OTLP/HTTP collector base URL (spans go to `<url>/v1/traces`). Unset → tracing fully off: no exporter, no span middleware, one nil check on the hot path. See [Tracing](#tracing-opentelemetry) |
| `OTEL_TRACES_SAMPLER_ARG` | `0.01` | Root-span sampling ratio 0..1 (parent-based); bad values → default, out of range → clamped |
| `FENCEPOST_ENVIRONMENT` | `production` with `CONTROL_URL`, else `dev` | `deployment.environment` resource attribute on traces (same variable as the control plane) and the environment table bundles must be published for. Anything but `dev`/`test` makes decide refuse to start while `FENCEPOST_JWT_SECRET` or `INTERNAL_TOKEN` is empty or at its dev default — so a deployment with a control plane and no explicit `FENCEPOST_ENVIRONMENT=dev` never runs with the forgeable dev JWT secret |
| `UA_HASH_KEY` | derived from `FENCEPOST_JWT_SECRET` | Key of the events' `ua_hash` (HMAC-SHA-256, first 8 bytes). Keep it stable per deployment: a change splits distinct-UA counts at that point |
| `FEATURE_LOGGING` | `0` | `1` logs a sample of feature vectors + the served verdict to the ClickHouse `features` table (`infra/clickhouse/006_features.sql`). See [ML scoring](#ml-scoring-shadow-mode) |
| `FEATURE_LOG_RATE` | `0.01` | Sampling probability for feature rows, (0, 1]; out of range → default. Rows carry `sample_rate` = 1/rate |
| `MODEL_FILE` | unset | Shadow model (`fencepost-tree-ensemble` JSON from `services/trainer`). Validated at boot; a bad file is logged and decide runs without shadow scoring. **Never changes a verdict** |
| `REDIS_BREAKER_FAILURES` | `50` | Consecutive Redis network failures (with no success for 100 ms) that open the fail-fast breaker for 1 s; `0` or negative switches it off. See [Hot path and Redis](#hot-path-and-redis) |
| `TABLES_S3_BUCKET` | unset | Switches on the [table publisher](#table-publisher-multiple-pops): bot tables and site policies come from published bundles. Unset → `BOTS_FILE` / bots.json from disk and per-site policy pulls, exactly as before |
| `TABLES_S3_ENDPOINT` | — | S3-compatible endpoint (`https://fsn1.your-objectstorage.com`, `http://minio:9000`); required with the bucket |
| `TABLES_S3_REGION` | `us-east-1` | SigV4 region |
| `TABLES_S3_ACCESS_KEY` / `TABLES_S3_SECRET_KEY` | unset | Read-only credentials for the bucket |
| `TABLES_S3_PREFIX` | `fencepost/tables/` | Key prefix (letters, digits, `/ . - _`) |
| `TABLES_S3_PATH_STYLE` | `1` | `0` = virtual-host addressing (`<bucket>.<host>`) |
| `TABLES_PUBLIC_KEY` | unset | Base64 Ed25519 key that verifies the manifest (`fencepost-control tables keygen`). **Required** outside `dev`/`test`: decide refuses to start with a bucket and no key; in dev an unset key means checksums only |
| `TABLES_REDIS_URL` | `REDIS_URL` | Redis whose `TABLES_CHANNEL` announces new bundles (the control plane's); unset and no `REDIS_URL` → poll only |
| `TABLES_CHANNEL` | `fencepost:tables` | Pub/sub channel |
| `TABLES_POLL_INTERVAL` | `60s` | Fallback poll for missed notifications (Go duration, ≥ 1s); a conditional GET of `latest.json` |
| `TABLES_CACHE_DIR` | unset | Keeps the last verified bundle on disk, so a restart while the bucket is unreachable still serves it |

### License endpoint and revocation

`GET /v1/license` is unauthenticated, so it is bounded
(`internal/license`):

- keys outside `fp_(live|test)_[A-Za-z0-9_]+` or longer than 64 bytes are
  refused (401) before any cache slot or control-plane call;
- entitlements are cached 60 s in a fixed-size LRU (10 000 entries) keyed by
  the key's SHA-256, never the key itself; concurrent lookups of one key
  share one control-plane call;
- keys not cached as valid cost one token of a per-client-IP budget (2/s,
  burst 30; the IP comes after chi's `RealIP`, so forged forwarded headers
  can dodge it), and cache misses share a global budget of 20/s (burst 50)
  per instance → 429 with `Retry-After`.

License JWTs live 24 h (SDKs refresh every 6 h) but are **revocable**: each
carries `kh`, the SHA-256 hex of its key (the hash the control plane stores
keys under). Decide re-checks every hash it sees against
`/internal/v1/entitlements` (`X-Fencepost-Key-Hash`) at most every 5
minutes, in the background, and answers 401 `license revoked` once the key
is revoked, expired past its rotation overlap or its site suspended. The
request path only reads a map; a control plane that cannot be reached keeps
the last known state (fail open). Tokens minted before the claim existed
stay valid until they expire.

### Data residency (regions)

Each site has a data region (`eu`, the default, or `us`, opt-in) chosen in the
control plane (`Site.data_region`). Decide enforces it on every write:

1. `GET /v1/license` asks the control plane's entitlements endpoint, which
   returns the site's `region`; decide signs it into the license JWT
   (`region` claim). A token without the claim (minted before regions
   existed) means `eu`, where every event was stored until now.
2. `POST /v1/events` pushes each batch with the authenticated site's region
   (`events.Sink.PushRegion`); pay-per-crawl ledger rows do the same.
3. `events.NewRegionalSinks` builds one sink per configured region from the
   per-region variables above. The batch goes to its own region's ClickHouse
   and/or Kafka topic **or nowhere**: a region with no configured sink drops
   the rows and counts them (`Sink.RegionDropped()`, plus a warning at most
   every 10 s per region: `events: no sink configured for data region, rows
   dropped`). Rows are never redirected to another region's store, which is
   the violation residency exists to prevent.
4. Shared reputation (layer 5) is read from the request's region only
   (`REPUTATION_REDIS_URL_<R>`); a cross-region lookup would itself send the
   visitor's IP prefix to the other region.

Backwards compatibility: with only the old single variables
(`CLICKHOUSE_URL`, `KAFKA_TOPIC`, `KAFKA_BROKERS`, `EVENTS_SINK`, `REDIS_URL`)
decide behaves exactly as before for `eu` sites, and `us` sites' events are
dropped (counted) until `CLICKHOUSE_URL_US` and/or `KAFKA_TOPIC_US` is set.

Not covered by region routing (documented, not enforced): the hot-path
ephemeral state (rate counters, behaviour `site:ip` keys, JA4 observations,
metering) lives in the `REDIS_URL` of the decide instance that served the
request, and the request itself is processed wherever that decide runs. Full
residency of the hot path means running a decide per region and pointing that
region's SDKs at it. Feature logging (`FEATURE_LOGGING`, off by default)
writes to the default region's ClickHouse only.

### Path matching (and what SDKs must send)

Every path rule — policy routes and their modes, charge routes, challenge
routes and honeypots — matches `policy.NormalizePath(path)`, never the raw
value (`internal/policy/path.go`), with the SDKs' rules (shared vectors
`packages/testdata/paths.json`, copied to `internal/policy/testdata/` and
checked by `TestNormalizePathMatchesSDKVectors`): query and fragment cut;
a percent-escape decoded when its bytes form valid UTF-8, except `%25` `%2F`
`%3F` `%23` and control characters; every escape left encoded (also
non-UTF-8 bytes) written with upper-case hex; a malformed escape kept as is;
raw control or non-UTF-8 bytes percent-encoded; runs of `/` collapsed;
`.`/`..` segments resolved (never above the root); a trailing `/` kept.
Normalising twice changes nothing. Matching is **case-insensitive by
default** (`/BLOG/x` hits `/blog/*`), and an exact rule covers one trailing
slash (`/pricing` hits `/pricing/`); a site whose router is case-sensitive
can set `"case_sensitive_paths": true` in its policy (not exposed in the
dashboard yet). Honeypots always match case-insensitively. Without this,
`/%62log/x`, `//blog/x` or `/BLOG/x` reached the same handler as `/blog/x`
but dodged its rule.

**SDK contract:** for unsigned requests the SDKs send the normalised path
(the same rules; they also key their verdict cache by ip + ua + method +
normalised path and apply their `routes` filter to it). A request carrying
a Web Bot Auth signature is sent with its exact raw path (and query), because
the signature covers `@path`/`@query`/`@target-uri` as the client sent them:
decide verifies the signature over the path as received and normalises it
before every rule match.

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

### Event ingestion (`POST /v1/events`)

The body is either a bare JSON array of rows or the SDK envelope
`{"events":[…]}`. The handler answers 202 at once and queues the rows without
blocking (overflow is dropped and counted); the sink then inserts them into
ClickHouse (`events` table, JSONEachRow, async insert), publishes them to
Kafka, or both, per `EVENTS_SINK` — always the store of the site's data region
(see [Data residency](#data-residency-regions)). Without `CLICKHOUSE_URL` the
`eu` rows go to an in-memory ring and a count is logged.

Every row passes through `internal/events/normalize.go` first. Rows are
tenant input, so **both shapes go through one column allowlist**: every row is
decoded, every `events` column re-derived and range-checked, and the row
re-encoded with exactly those columns — nothing is forwarded verbatim. Rows
that are not JSON objects are dropped. This keeps the "/24 or /48 only"
guarantee for every producer and stops one tenant's row from failing the
shared multi-tenant JSONEachRow insert for everyone else.

- **SDK rows** (they carry `rid` and no `request_id`):

  | SDK field | Column | Mapping |
  |---|---|---|
  | `rid` | `request_id` | ≤ 64 chars, control characters removed |
  | `ts` | `ts` | epoch ms (Node, Go) or epoch s (Python, any value < 1e11) → `DateTime64(3)` UTC; missing, invalid or outside [now − 48 h, now + 5 min] → now |
  | `path` | `route` | normalised like policy paths (`policy.NormalizePath`: query cut, escapes decoded, `//` and dot segments resolved), ≤ 1024 chars |
  | `method` | `method` | upper-cased, letters only (≤ 16), else `""` |
  | `family` | `family` | `[a-z0-9:_.-]` ≤ 128, else `unknown` |
  | `verified` | `verified` | `true` → 1, anything else → 0 |
  | `score` | `score` | rounded, clamped 0–100 |
  | `verdict`, `mode` | `verdict`, `mode` | one of allow/limit/cache/tarpit/block (else `allow`); `enforce` or `monitor` |
  | `status` | `status` | kept when 0–999 |
  | `ip` | `ip_prefix` | **/24 (IPv4) or /48 (IPv6) network only**; the address is dropped |
  | `ua` | `ua_hash` | **first 8 bytes of HMAC-SHA-256(`UA_HASH_KEY`, ua)** as UInt64; the string is dropped. Keyed so a dictionary of common UAs cannot reverse it; it is a pseudonym, not anonymous |
  | `ja4` | `ja4` | a valid JA4 shape (`[a-z0-9_]`, ≤ 64) or `""` |
  | `source` | `fastpath` | `"fastpath"` → 1, else 0 |
  | `referer_host` | `referer_host` | sanitised, see below |
  | `sample_rate` | `sample_rate` | clamped, see below |
  | `charged` | `charged` | pay-per-crawl charged allow: `true` → 1, anything else or absent → 0 (`infra/clickhouse/005_charged.sql`) |

  Any other SDK field is discarded, so the raw IP and User-Agent never reach
  the analytics store.
- **Schema-shaped rows** (the lab simulator, or any producer already speaking
  the `events` columns) get the same treatment column by column: `ip_prefix`
  is re-derived from whatever address or prefix was sent (a `/32` or a bare
  address becomes its /24); a numeric `ua_hash` is kept as an opaque
  per-tenant value (a raw `ua`, if sent, is hashed with the key instead);
  `asn`, `country` (two letters), `latency_us` and `fastpath` are
  range-checked; unknown columns are dropped.
- **On every row:** `site_id` is always the license's site (a producer cannot
  write into another site); `referer_host` is reduced to a bare lower-cased
  host — scheme, port, path, query and a leading `www.` stripped, non-http(s)
  URLs and anything that is not a hostname become `""`; `sample_rate` (the
  row's weight: 1 row stands for N requests) is clamped to 1..1000, missing or
  non-numeric → 1.

**Bounds.** A batch may hold at most 5000 rows (413 otherwise); each site may
post 5000 rows/s with bursts of 20 000 per decide instance (429 with
`Retry-After` otherwise; `ratelimit.Buckets`, in-process). If ClickHouse
still rejects a batch, it is retried once **per site**, so only the
offending site's rows are lost.

**Shared reputation never reads these rows.** Their score, verdict and
sample_rate are whatever the tenant claims; see
[Shared reputation: trust model](#shared-reputation-trust-model).

### Shared reputation: trust model

Shared reputation (layer 5, `fp:rep:ip:<prefix>` / `fp:rep:ja4:<ja4>`) is
cross-tenant, so only decide-authored evidence feeds it
(`internal/events/evidence.go`, scorer `reputation.py`):

1. **Decide records its own conclusion per decision.** Each `/v1/decide` of
   unverified traffic emits one evidence record: `site_id` (license), the
   request's /24 or /48 and valid JA4, `bad` (score *before* any reputation
   signal ≥ 60, so reputation cannot feed itself) and `hard` (bad and verdict
   block/limit). Verified identities and allowlisted requests emit nothing.
2. **Only decide can mark evidence.** Records go to the region's Kafka topic
   with the message header `fp-kind: evidence`, set only by decide's producer.
   `/v1/events` rows are published without it whatever their body says; the
   scorer inserts headerless rows into ClickHouse and never counts them, and
   never inserts evidence. Who can produce to the topic is trusted (internal
   network only, as before).
3. **No single tenant decides.** A tenant still chooses which IP / JA4 its
   decide calls are about, so the scorer caps every site's contribution per
   identifier (50 decayed decisions) and publishes 0 until at least
   `REP_MIN_SITES` (default 3) distinct sites reported bad evidence. Memory is
   bounded (200 000 identifiers, 64 sites each).
4. **Residual risk:** an operator controlling several sites (sybil tenants)
   can still reach the site threshold for an identifier nobody else sees.
   The effect is bounded: reputation adds at most +20 and only to requests
   still in the unsure band. See docs/security/threat-model.md.

Evidence needs the Kafka sink (`EVENTS_SINK=kafka|both`); with ClickHouse
only there is no scorer and no reputation, as before.

### Pay-per-crawl (beta)

"Make AI pay for your content": a policy may answer verified AI crawlers with
HTTP 402 and a price, and let them through once they declare they will pay.
**This is protocol + policy + ledger only. Nothing is settled** — no payment
provider, no invoices, no payouts. "Charged" means "would be billed".

**Policy schema.** `charge` is a sixth policy action (never a verdict, see
below). The price sits next to the action so `actions` stays a plain string
map:

```json
"default_actions": { "ai_training": "charge" },
"routes": [{ "pattern": "/premium/*", "actions": { "ai_search": "charge" },
             "prices": { "ai_search": 0.01 } }],
"family_actions": { "openai:gptbot": "charge" },
"charge": { "default_price_usd": 0.002, "prices": { "ai_agent": 0.005 }, "fallback": "block" }
```

Price resolution: route `prices[group]` > `charge.prices[group]` >
`charge.default_price_usd` (USD per request, 0 < price ≤ 1, compared as integer
micro-dollars). Precedence is unchanged: allowlist > `family_actions` > route
action > default action. Only `ai_training`, `ai_search` and `ai_agent` are
chargeable. The control plane rejects `charge` for search engines (and for
`unverified_automation` / `unknown`, which have nobody to bill); decide
re-checks it and resolves such a rule, or a charge without a valid price, to
the fallback (`internal/policy/charge.go`).

**Evaluation** (`internal/api/charge.go`, wire format in `internal/paycrawl`):

| Request | Mode | Response |
|---|---|---|
| signed (bound Web Bot Auth signature, see below), `crawler-max-price` ≥ price, or `crawler-exact-price` = price | enforce | `verdict:"allow"`, `status:200`, `charged:true`, `headers:{"crawler-charged":"USD 0.002","crawler-receipt":"fpr_…"}` |
| verified by IP range only (or an unbound signature), with a sufficient offer | enforce | `verdict:"block"`, `status:402`, `headers:{"crawler-price":…,"crawler-error":"SignatureRequired"}`: a price header alone never buys access, because nobody would be billable for it |
| verified, no intent / too low / unparseable / both headers sent | enforce | `verdict:"block"`, `status:402`, `headers:{"crawler-price":"USD 0.002"}` (+ `crawler-error: InvalidCrawlerExactPrice` for a wrong exact price), `body` explaining the retry |
| verified | monitor | would-be verdict (allow if the offer covers the price, else block), `status:200`, no headers — passes through |
| not verified (IP range or Web Bot Auth), or spoofed | any | the `charge.fallback` action (default `block`), normal TTL |

Every charge response also carries `charge: {outcome, price_usd, currency,
offer_usd?, receipt?, beta: true}` and `ttl: 0`, and appends `;charge:<outcome>` to
`reason`. The crawler is charged the configured price, never its max.
Fail-open as always: any internal error is an allow, i.e. a free page.

**SDK compatibility (works with the SDKs as shipped).** The node, python and go
SDKs only know allow/limit/cache/tarpit/block: Go and Node treat any other
verdict as an invalid decide response and fail open (the crawler would get
the page for free), Python passes it through. So decide never emits a
`charge` verdict: a payment demand is `verdict:"block"` + `status:402`, which
all three already enforce with the given status. `ttl: 0` keeps it out of the
SDK verdict caches (all three only cache `ttl > 0`), so every request is priced
and ledgered.

Since 7654783 the Node, Python and Go SDKs and the Cloudflare Worker template
also forward `crawler-max-price` / `crawler-exact-price` in `hdr`, set the
response `headers` map (only names matching `^crawler-[a-z0-9-]{1,48}$`, CR/LF
-free values, at most 8 — never `Set-Cookie`, `Location` or `Content-Type`),
use `body` for the 402 (at most 2 KB, request id appended), never cache a charge
decision and never sample a charged allow away. They send a `charged` boolean in
events, which `/v1/events` normalisation maps to the `events.charged` UInt8
column (`infra/clickhouse/005_charged.sql`, DEFAULT 0 for older producers) —
handy for joining traffic and charges, but the `crawl_ledger` table below stays
the source of truth for charges.

**Ledger.** Decide writes one row per
charge decision itself into the ClickHouse `crawl_ledger` table
(`infra/clickhouse/004_crawl_ledger.sql`; outcome charged | payment_required |
would_charge | unverified, price/offer in micro-USD, family, route, mode, no
IP or UA, `sample_rate` 1). The control plane serves it at
`GET /api/v1/monetize?range=` (sample-weighted, demo fallback flagged
`demo: true`) and the dashboard shows it at `/monetize`.

**Receipts (settlement stage 0, nothing settled).** Only a request whose
identity was proven by a Web Bot Auth signature *bound to it* (`wba:bound`:
a nonce, `@path`/`@target-uri`/`@request-target` covered, `@authority` a
registered domain of the site) can be charged at all: a range names a
network, and an unbound signature can be lifted from one request and reused.
Every charged request gets a receipt id — `fpr_` + 120 random bits, lower-case base32
(`^fpr_[a-z2-7]{24}$`), generated once at the charge — in the
`crawler-receipt` response header (a Fencepost addition; no published
convention has one) and in `charge.receipt`. The ledger row stores it with
`signed` and `currency` (`infra/clickhouse/007_crawl_receipts.sql`). Unsigned
crawlers get the 402 with `crawler-error: SignatureRequired` (a Fencepost
addition); ledger rows of those demands have `signed = 0`. The `crawler-` prefix is deliberate:
every shipped SDK already forwards `^crawler-[a-z0-9-]{1,48}$` response
headers unchanged, so no SDK change is needed. Ledger inserts set
`input_format_skip_unknown_fields=1`, so a ClickHouse that has not applied
007 yet keeps the known columns instead of rejecting the batch. Monthly
statements per operator: apps/control/README.md "Pay-per-crawl statements".

**Header convention and sources.** There is no IETF standard for crawler
payments. The header names and the `USD 0.01` value format follow
Cloudflare's pay per crawl, the most established public convention:

- Cloudflare docs, "Crawl pages" (AI owner side): `crawler-price` on the 402,
  `crawler-exact-price` / `crawler-max-price` on the request (one per request),
  `crawler-charged` on the 200, `crawler-error: InvalidCrawlerExactPrice`, and
  the payment header must be a covered component of the Web Bot Auth
  signature — <https://developers.cloudflare.com/ai-crawl-control/features/pay-per-crawl/use-pay-per-crawl-as-ai-owner/crawl-pages/>
- Cloudflare blog, "Introducing pay per crawl" (July 2025): the same four
  headers, `USD XX.XX` format, Web Bot Auth for identity —
  <https://blog.cloudflare.com/introducing-pay-per-crawl/>
- x402 (Coinbase, agent payments) is a different 402 scheme with
  `PAYMENT-REQUIRED` / `PAYMENT-SIGNATURE` / `PAYMENT-RESPONSE` headers
  carrying base64 payment objects; not implemented (settlement is out of
  scope) — <https://docs.cdp.coinbase.com/x402/core-concepts/how-it-works>
- The only IETF item found is the expired 2017 `draft-hope-bailie-http-payments`
  ("Pay" header) — <https://potaroo.net/ietf/idref/draft-hope-bailie-http-payments>

**Not verified / deliberately not done:**

- Sub-cent prices are emitted as `USD 0.002`. Cloudflare's examples only show
  two decimals (`USD 0.01`, `USD XX.XX`); whether crawlers accept more
  precision is unverified.
- `crawler-error` codes other than `InvalidCrawlerExactPrice` are not
  published, so none are emitted (e.g. when both request headers are sent the
  402 carries no error code).
- Cloudflare requires the payment header to be covered by the Web Bot Auth
  signature. Decide does not check that yet: a bound signature (nonce,
  request target, registered authority) makes a charge billable.
  IP-range-verified crawlers are never charged or let through for a price
  (402 `SignatureRequired`).
- Currency is USD only; other currencies are treated as no intent.
- No settlement, no per-crawler accounts or budgets, no invoicing (stage 0 is
  receipts + statements only; stages 1–2 in TODO.md).

### Web Bot Auth (signed bots)

Layer 1 also verifies **Web Bot Auth** (WBA): HTTP Message Signatures
(RFC 9421) made with Ed25519 keys the operator publishes in a key directory
(IETF webbotauth drafts `draft-meunier-web-bot-auth-architecture` and
`draft-meunier-http-message-signatures-directory`). OpenAI signs its ChatGPT
agent traffic this way (see *Known signers* below). A valid signature proves the operator regardless of the
source IP, so it is the strongest identity signal: it sets `verified: true`
for the family the origin vouches for (evidence `wba:verified`, score 90)
and **overrides the IP-range check** — a signed agent from an unexpected IP
is still verified, and a plain-browser UA (e.g. ChatGPT agent) is identified
by the signature alone. Implementation: `internal/wba`.

**What is verified**

- `Signature-Input` / `Signature` parsed as RFC 8941 dictionaries; labels
  with `tag="web-bot-auth"` are tried (untagged ones only if none is tagged;
  other tags ignored). First label that verifies wins.
- Signature base per RFC 9421 §2.5 for `@method`, `@authority`, `@scheme`,
  `@path`, `@query`, `@request-target`, `@target-uri` and header fields
  (trimmed values of repeated lines joined with `, `; `;key="…"` for
  dictionary fields), ending with the canonically re-serialized
  `"@signature-params"` line.
- `@authority` and `signature-agent` must be covered; `created` is required
  and may be ≤ 60 s in the future; `expires`, when present, must not have
  passed (without `expires`, `created` must be ≤ 5 min old); `alg`, when
  present, must be `ed25519`.
- `keyid` is matched against the RFC 7638 JWK thumbprint of each directory
  key (`base64url(sha256({"crv":"Ed25519","kty":"OKP","x":"…"}))`).

**Key directory.** Keys come from
`https://<Signature-Agent origin>/.well-known/http-message-signatures-directory`
(`{"keys":[JWK…]}`, Ed25519 OKP keys only), fetched **in the background, never
on the hot path**: cached 1 h (stale keys keep serving while a refresh runs),
failures negatively cached 5 min, max 64 origins, 2 s timeout, 64 KB cap,
no redirects. Only allowlisted origins are ever fetched: those of families
whose table entry lists `"wba"` in `verify` (from the family's optional
`wba_origins` in `packages/bots/bots.json`, else the built-in per-operator
default in `internal/wba/registry.go` — only OpenAI → `https://chatgpt.com`),
plus `WBA_EXTRA_ORIGINS`. When an origin vouches for
several families (OpenAI: GPTBot, ChatGPT-User, OAI-SearchBot) the
UA-claimed family wins, else the `agent` family.

**Fail open.** A key-cache miss evaluates the request without WBA (evidence
`wba:pending`) and schedules the fetch; the next request verifies. An invalid
signature (`wba:invalid`), an unreachable directory (`wba:keys_unavailable`)
or a non-allowlisted origin (`wba:untrusted_origin`) is treated as no
signature at all — never as impersonation by itself (the IP check still
applies as before).

**Assumptions** (where the drafts are still moving):
`Signature-Agent` is accepted as an sf-string with an https origin, or as an
sf-dictionary keyed by signature label (later draft revisions); a URL ending
in the well-known directory path is reduced to its origin. The directory
response's own signature is not verified (trust = HTTPS + allowlist).

**Binding and replay** (`internal/wba/registry.go` `Service.Check`,
`replay.go`):

- No signature is valid for more than 5 minutes (`expires - created`, or
  `created` age without `expires`), plus 60 s clock skew.
- When the site has registered domains (control plane `Site.domains`, signed
  into the license as the `domains` claim), `@authority` must be one of them
  or a subdomain (`*.d` = subdomains only); otherwise the signature is
  invalid. The authority is the Host the customer's server saw, which the
  client controls, so without this a signature a crawler made for another
  site could be presented here. Sites without registered domains still
  verify signatures (identity) but never bind them.
- A signature with a `nonce` is accepted once per (keyid, nonce) within its
  validity window: `fp:wba:nonce:<hash>` `SET NX` in Redis (shared by every
  instance), else a bounded per-process set. A store error accepts the nonce
  (fail open). A replay is invalid.
- *Bound* = nonce + request target covered + registered authority. Only bound
  signatures carry `wba:bound` and can be charged.
Component parameters other than `;key` (`sf`, `bs`, `req`, `tr`, `name`) are
unsupported → invalid.

**Known signers** (checked 2026-10-15; only verified origins are built in):

| Operator | Origin | Status | Source |
|---|---|---|---|
| OpenAI (ChatGPT agent) | `https://chatgpt.com` | **Verified, built in.** Directory 200, `application/http-message-signatures-directory+json`, one Ed25519 OKP key whose `kid` is its RFC 7638 thumbprint, `"signature_agent":"https://chatgpt.com"` | OpenAI help center, [ChatGPT agent allowlisting](https://help.openai.com/en/articles/11845367) (Signature, Signature-Input, `Signature-Agent: "https://chatgpt.com"`, keys at the well-known directory); the live directory. Set as `wba_origins` on `openai:chatgpt-user` in `bots.json` and as the OpenAI operator default |
| Browserbase | `https://www.browserbase.com` | Directory 200 with Ed25519 keys; no table family | Cloudflare signed-agents launch partner. Enable with `WBA_EXTRA_ORIGINS` if wanted |
| Anchor Browser | `https://api.anchorbrowser.io` | Directory 200 with an Ed25519 key; no table family | Cloudflare signed-agents launch partner. Enable with `WBA_EXTRA_ORIGINS` if wanted |
| Anthropic | — | No directory (404 at anthropic.com, www.anthropic.com, claude.ai, claude.com, api.anthropic.com); no published signing docs found | not built in |
| Perplexity | — | No directory (404 at perplexity.ai, www.perplexity.ai); no published signing docs found | not built in |

OpenAI's crawler page ([developers.openai.com/api/docs/bots](https://developers.openai.com/api/docs/bots))
documents only IP ranges for GPTBot, OAI-SearchBot and ChatGPT-User; signing
is documented for the agent product only. Because the OpenAI default applies
to every OpenAI family that lists `"wba"`, a signature from `chatgpt.com`
resolves to the UA-claimed OpenAI family, else to `openai:chatgpt-user`
(the `agent` family). Re-check this table when an operator announces
signing; add the origin to `wba_origins` in `bots.json` (preferred) rather
than to the built-in map.

**SDK forwarding requirement.** WBA only works when the SDK sends:

- in `hdr`: `signature`, `signature-input`, `signature-agent` (verbatim,
  every occurrence), plus any other header the signature covers;
- `authority`: the `Host` (or `:authority`) the customer's server saw — new
  optional field on `POST /v1/decide`;
- `method` and `path` as today; `path` must include `?query` if a signer
  covers `@query`, `@request-target` or `@target-uri`; optional `scheme`
  (default `https`).

Without `authority` no signature can verify (the request is simply scored
without WBA).

## Scoring (plan §5, layers by cost)

1. **Declared identity** — UA token match against the bot-family tables
   (longest token wins). Family with published ranges + IP inside → verified
   (score 90). IP outside published ranges → **impersonator**, score ≥ 95,
   family `spoofed:<claimed>`. No published ranges → claim taken at face
   value (75, unverified) — this also applies to search engines whose
   `ip_ranges` are empty in the tables (unverifiable ≠ spoofed). Verified
   search engines map to policy group `search_engine` (default allow).
   A valid Web Bot Auth signature (see above) verifies the family
   independently of the IP and takes precedence over the range check.
2. **Network** — datacenter CIDR seed list (a few AWS/GCP/Azure/Hetzner/DO
   ranges only — a seed, replaced in production by the table publisher) +25;
   raw tool UAs (python-requests, curl, Go-http-client, Scrapy, …) +50;
   missing Accept-Language/Accept/Referer +10/+8/+5.
3. **Rate** — per-IP sliding-window rate (Redis or memory): ≥30/min +10,
   ≥120/min +20.

Layers 4–5 cost more, so they run only when layers 1–3 were inconclusive:
family still `unknown` and score below 60 (`score.Result.Inconclusive`).
Each detector is optional and fails open to "no signal". The 4a/4b/4d
lookups and the two reputation reads are independent, so they run
concurrently and their signals are applied in the order listed below; one
that errors, panics or misses the store deadline (`REDIS_HOT_PATH_TIMEOUT`)
adds nothing. See *Hot path and Redis* under Operational notes.

4. Late heuristics:
   - **4a Behaviour** (`internal/behaviour`, per `site:ip`, Redis or
     memory) — honeypot path hit +40 (embedded default list such as
     `/wp-login.php`, `/.env`, `/.git/*`, or the policy's `honeypots`), an
     IP that hit a honeypot in the last hour +20, ≥10 requests with almost
     no asset fetches +15, metronomic timing (≥8 gaps, mean < 10 s,
     CV < 0.15) +15.
   - **4b JA4** (`internal/ja4`, only when the SDK sends a valid `ja4`:
     `[a-z0-9_]`, ≤ 64 bytes, anything else is ignored everywhere) — one
     fingerprint with > 5 distinct UAs in 10 min **from one source /24 or /48
     on one site** +25 (counter key `fp:ja4:ua:<site>:<prefix>:<fnv64 of the
     ja4>`; a global counter let one tenant's traffic, or a forged field,
     flag every visitor sharing a common browser JA4 on every site), a
     raw-tool TLS shape from a small embedded seed list +20. A missing
     `ja4` is neutral.
   - **4c Client challenge** — see *Client challenge (opt-in)*; a solved
     token −30. Unlike 4a/4b it runs for every request on an enabled route,
     not only inconclusive ones.
   - **4d HTTP/2 fingerprint** (`internal/h2fp`, only when the SDK sends
     `h2`) — see *HTTP/2 fingerprint* below. Browser UA on a library
     fingerprint +35 (partial capture +25), browser UA on another browser's
     fingerprint +20, > 5 distinct UAs on one fingerprint from one `site:ip`
     in 10 min +15, fingerprint matching the claimed browser −5. A missing
     or malformed `h2` is neutral.
5. **Shared reputation** (`internal/reputation`, read-only Redis keys the
   scorer writes: `fp:rep:ip:<prefix /24|/48>` and `fp:rep:ja4:<ja4>`,
   values 0–100, cached in-process 60 s) — ≥70 +20, 40–69 +10 per key.
   `REDIS_URL` unset or key missing → skipped. `fp:rep:asn:*` is reserved
   but neither written nor read (decide has no ASN database). What may feed
   these keys: [Shared reputation: trust model](#shared-reputation-trust-model).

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

### HTTP/2 fingerprint

`POST /v1/decide` takes an optional `h2` string: the client's HTTP/2
fingerprint in the Akamai format (E. Shuster, "Passive Fingerprinting of
HTTP/2 Clients", Black Hat EU 2017):

```
SETTINGS|WINDOW_UPDATE|PRIORITY|PSEUDO_HEADER_ORDER
1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p
```

SETTINGS are the `id:value` pairs of the client's first SETTINGS frame in
the order sent; WINDOW_UPDATE the first connection-level increment (0 if
none); PRIORITY the `stream:exclusive:depends_on:weight` tuples sent
before the first HEADERS (0 if none); the last part the order of
`:method :authority :scheme :path` as `m a s p`. Parsing normalises case,
whitespace, `,` between settings, an empty PRIORITY and `masp` without
commas. A value with `*` for WINDOW_UPDATE and/or PRIORITY is **partial**
(the Node SDK's `node:http2` capture): its settings are compared as
non-default values of ids 1–6 and 8, sorted, and only the parts it has are
compared. Anything that does not parse is ignored.

Where a fingerprint can come from: application middleware never sees the
HTTP/2 frames, because TLS and HTTP/2 end at the web server or proxy.

| capture point | availability |
| --- | --- |
| Fronting proxy header (SDKs forward `x-h2-fingerprint` by default, configurable) | full; e.g. nginx with [nginx-ssl-fingerprint](https://github.com/phuslu/nginx-ssl-fingerprint) `$http2_fingerprint`. No documented built-in in Caddy, Envoy, Cloudflare or Fastly found. The proxy must overwrite the header, or clients can set it. |
| Node SDK on `node:http2` | partial: `session.remoteSettings` (effective values, no order) + pseudo-header order from `rawHeaders`; no WINDOW_UPDATE / PRIORITY |
| Go `net/http` | not available: the server does not expose the client's SETTINGS, WINDOW_UPDATE or PRIORITY frames to handlers |

Seed list (`internal/h2fp/seeds.go`, a **seed**, not a fingerprint
database, extended via the table publisher like the JA4 and datacenter
seeds):

| seed | fingerprint | source |
| --- | --- | --- |
| chrome (Chromium) | `1:65536;2:0;4:6291456;6:262144\|15663105\|0\|m,a,s,p` | curl-impersonate `tests/signatures/chrome_150.0.7871.127_macOS.yaml` |
| firefox (PRIORITY not compared) | `1:65536;2:0;4:131072;5:16384\|12517377\|0\|m,p,a,s` | curl-impersonate `firefox_144.0.0_linux.yaml`, `firefox_133.0.3_linux.yaml` |
| safari-18 | `2:0;3:100;4:2097152;8:1;9:1\|10420225\|0\|m,s,a,p` | curl-impersonate `safari_18.0_macOS.yaml` |
| safari-26 (also iOS) | `2:0;3:100;4:2097152;9:1\|10420225\|0\|m,s,a,p` | curl-impersonate `safari_26.0.1_macOS.yaml`, `safari_26.0_iOS.yaml` |
| go-net-http | `2:0;4:4194304;5:1048576;6:10485760\|1073741824\|0\|a,m,p,s` | measured, Go 1.27.2; matches `net/http/internal/http2/transport.go` |
| curl | `3:100;4:10485760;2:0\|1048510465\|0\|m,s,a,p` | measured, curl 8.7.1 / nghttp2 1.62.0 |
| python-httpx | `1:4096;2:0;4:65535;5:16384;3:100;6:65536\|16777216\|0\|m,a,s,p` | measured, httpx 0.28.1 + h2 4.x |
| node-http2 (any pseudo order) | `\|0\|0\|m,a,s,p` | measured, Node.js 24.3.0 `http2.connect()` |

"Measured" means captured on 2026-10-15 with a local h2c server built on
`golang.org/x/net/http2`'s Framer. The browser UA family is read from the
UA: Chromium (`Chrome/`, `Edg/`), Firefox, Safari — and every iOS browser
counts as Safari, since they all use WebKit's network stack. Tools that
copy a browser's fingerprint (curl-impersonate, curl_cffi) are not caught
by the seed match; the UA-rotation counter (the JA4 tracker, keyed
`h2:<site>:<ip>:<fp hash>` — per IP because all Chrome users share one
fingerprint) and the other layers still apply. The weights add up to at
most +50, so this layer alone never crosses the 60 band edge.

## ML scoring (shadow mode)

"Rules first, model later" (build plan; [ADR 0003](../../docs/adr/0003-ml-scoring.md)).
`internal/model` turns each decision's evidence into a versioned feature vector
(v1: 31 integer-valued features: identity match kind, WBA status, layer-2 flags,
header flags, rate, behaviour/JA4/reputation outcomes, challenge, and the rule
score; never a raw IP, UA, path or JA4), logs a sample of them, and scores them
with an optional gradient-boosted tree ensemble **in shadow mode only**: the
shadow score is written to the `features` row next to the rule score and
nowhere else. It is not in the response, the events or the ledger, and
`TestShadowNeverAltersVerdict` asserts responses are byte-identical with and
without a model.

- Off by default. Without `FEATURE_LOGGING` and `MODEL_FILE`, `Server.Shadow`
  is nil and the hook is a nil check.
- The hook runs after the response is final, takes its inputs by value, and
  recovers its own panics (decide's fail-open handler would otherwise turn a
  shadow bug into a changed verdict).
- The feature sink is its own non-blocking queue (4096 rows, drop on overflow,
  batches of 500 / 1 s, async insert). It writes to `CLICKHOUSE_URL`, the
  default region, for every site. That is fine for the lab, but it must follow
  region routing before production use (ADR 0003, gate 5).
- Model file: format, feature version and exact names are checked; at most 500
  trees, depth at most 16, children after parents, one parent per node, finite
  numbers, float32-exact thresholds. Any violation rejects the whole file at boot.
- `go run ./cmd/model-check model.json` validates a file with the same loader;
  `-eval` scores JSON-lines vectors; `-bench` times them; `-schema` prints the
  feature schema the trainer pins.

Cost (Apple M2, shared machine, so numbers are noisy):

| what | ns/op | allocs |
|---|---|---|
| `Build` (feature vector) | ~35 | 0 |
| trained model, 100 trees / 618 nodes (synthetic, `model-check -bench`) | 290-430 | 0 |
| random full trees 200 × depth 6 (worst case for a 200-iteration model) | ~1600 | 0 |
| random full trees 500 × depth 8 (largest the loader accepts at that depth) | ~8500 | 0 |
| full `POST /v1/decide`, shadow off | 14 000-22 000 | 119 |
| full `POST /v1/decide`, trained model + logging at 1 % | 13 300-14 500 | 119 |

The decide-level difference is within run-to-run noise. Reproduce with
`go test -bench 'Score|Build|Observe' ./internal/model/` and
`BENCH_MODEL_FILE=… go test -bench DecideShadow ./internal/api/`.

Training and evaluation live in `services/trainer` (`uv run fencepost-train`,
`uv run fencepost-eval`, `--synthetic` for a run without ClickHouse). **A model
trained on sim-lab or synthetic data is not meaningful.** Its bots are the
simulator's own profiles, and its labels are weak labels derived from the
rules. Such a model is tagged `meta.synthetic: true` and exists to test the
pipeline.

## Operational notes

- **Fail-open**: panics and internal errors on `/v1/decide` return
  `{"verdict":"allow","reason":"error:..."}` with HTTP 200.
- **Hot reload**: `kill -HUP <pid>` or a changed mtime (polled every 60 s)
  reloads the bot tables file; a broken file never replaces a good snapshot.
  With the [table publisher](#table-publisher-multiple-pops) on, the file is
  only the boot fallback: once a published bundle is live, file changes and
  SIGHUP are ignored.
- **Metering**: per-site decision counters flush to the log (and Redis
  `fp:meter:<site>:<hour>` when available) every minute.
- **SDK heartbeats**: every call that passes the license check
  (`/v1/decide`, `/v1/events`, `/v1/tables`, `/v1/heartbeat`) marks its site as seen
  (`internal/heartbeat`, a map write); once a minute the latest time per site
  goes to `POST {CONTROL_URL}/internal/v1/heartbeats`, which the dashboard
  turns into connected / stale (no report for over 10 minutes) / never seen.
  A failed flush is retried with the next one; without `CONTROL_URL` nothing
  is recorded. So that an idle site does not show stale, every SDK with a
  long-lived process sends `POST /v1/heartbeat` about every 5 minutes
  (jittered) on its own; serverless and edge installs only report while they
  serve requests.
- **Graceful shutdown**: SIGINT/SIGTERM drains HTTP, flushes events,
  metering and the pending heartbeats.
- **Rate-limited warnings**: Redis errors of the rate counter, behaviour,
  JA4 and reputation stores, and late-layer timeouts/panics, log at most one
  line per source per 10 s (`internal/ratelog`) with `suppressed` (lines
  dropped since the previous one) and `total`. An outage shows up as one
  line per detector every 10 s, not one per request.

### Hot path and Redis

An inconclusive decision touches Redis in two phases: the rate counter
(sequential, because its count decides whether layers 4-5 run at all), then
behaviour, JA4, h2fp (on the JA4 tracker) and the reputation ip/ja4 reads,
all at once. In-memory trackers (no `REDIS_URL`) run inline on the request
goroutine.

Both phases share one deadline, `REDIS_HOT_PATH_TIMEOUT` (default 10 ms).
The SDKs give up after a 25 ms hard timeout including the network and
decide's target is p99 < 10 ms (build plan §6); a healthy same-PoP Redis
answers both phases in well under 2 ms. So a paused or partitioned Redis
costs a decision at most the budget and it still returns decide's answer
from layers 1-3 plus whatever did answer, before the SDK falls back to its
own default. A store that ignores the deadline is abandoned; its result is
discarded when it finally returns.

The go-redis clients (`REDIS_URL`, `REPUTATION_REDIS_URL_<R>`) are built
with `ContextTimeoutEnabled` (without it a context deadline never reaches
the socket), dial 1 s, read/write 200 ms, pool wait 100 ms and one retry;
the socket timeouts only bound calls without a deadline (boot ping,
metering flush). The URL's query parameters (`dial_timeout`,
`read_timeout`, `write_timeout`, `pool_timeout`, `max_retries`) override
them.

`go test -bench 'DecideInMemory|DecideRemoteState' ./internal/api/` drives
an inconclusive request with a JA4 and an h2 fingerprint through the full
router; the `RemoteState` fakes add a fixed delay per store call and vary
the source /48 and JA4 so the reputation cache never answers (the worst
case). Apple M2, go1.27.2, medians of 5 interleaved runs:

| benchmark | before | after | allocs/op before → after |
| --- | --- | --- | --- |
| `DecideInMemory` (no Redis: memory trackers, no reputation) | 17.1 µs | 18.4 µs | 149 → 157 |
| `DecideRemoteStateMemory` (remote fakes, 0 latency) | 17.4 µs | 28.8 µs | 152 → 170 |
| `DecideRemoteState200us` (200 µs per call) | 1.23 ms | 0.51 ms | 168 → 186 |
| `DecideRemoteState1ms` (1 ms per call) | 5.95 ms | 2.44 ms | 166 → 186 |

Six round trips in series became two. The zero-latency row is the cost of
the goroutines themselves (start and wake-up on idle cores in a benchmark
that runs one request at a time); it is only paid when the stores are
remote, against at least four saved round trips.

### Redis breaker

A Redis that is frozen (a paused container, a fork stall, a partition) used to
cost every decision the full `REDIS_HOT_PATH_TIMEOUT`, and every timed-out
call closed its connection and dialled a new one: a 10 s pause at 2,000
decisions/s turned into ~15,000 connection attempts. `internal/redisx.Breaker`
is a go-redis hook on the `REDIS_URL` and `REPUTATION_REDIS_URL_<R>` clients:
after `REDIS_BREAKER_FAILURES` (50) consecutive network failures with no
success for 100 ms it fails every call (dial, command, pipeline) at once for
1 s, then lets calls through again; a success closes it, 50 more failures
reopen it. Replies (misses, error replies) and cancelled contexts never count.
While it is open the decision comes from layers 1-3 in well under a
millisecond instead of 10 ms. Measured in [docs/perf](../../docs/perf/README.md).

### Load test

`go run ./cmd/loadtest` drives `/v1/decide` open-loop with a realistic mix
(browsers, declared bots from bots.json ranges and spoofed, raw tools, Web
Bot Auth signed agents) at increasing rates and prints p50/p95/p99/p99.9,
throughput, error and decide-fail-open rates; `scripts/load/run.sh` runs it
in-process with memory stores, against Redis in Docker, and with that Redis
paused. Method, machine and results: [docs/perf/README.md](../../docs/perf/README.md).

## Table publisher (multiple PoPs)

With one decide next to the control plane nothing changes: bots.json from
disk, policies pulled per site every 60 s. With several PoPs the control
plane publishes **versioned bundles** to S3-compatible object storage
(`apps/control` → `services/table_publisher.py`, `fencepost-control tables
publish`) and announces each on Redis pub/sub; `internal/tablesync` keeps
every decide in step:

```
<prefix>bundles/<seq>/bots.json       bot tables (the bots.json document)
<prefix>bundles/<seq>/policies.json   {"sites": {"<site id>": <policy as /internal/v1/policies serves it>}}
<prefix>latest.json                   {"manifest": "<base64>", "signature": "<base64 Ed25519>", "key_id": "…"}
```

1. **Boot**: fetch `latest.json` (5 s budget); unreachable → the bundle in
   `TABLES_CACHE_DIR`; none → the local tables until a bundle arrives.
2. **Verify**: the Ed25519 signature over the exact manifest bytes
   (`TABLES_PUBLIC_KEY`), each file's SHA-256 and size, `seq` strictly
   greater than the bundle in use (an older one is refused as a rollback),
   the manifest's `not_after` not passed and its `environment` equal to
   `FENCEPOST_ENVIRONMENT` (a staging bundle signed with the same key is
   refused), both documents parse. Manifests from publishers that predate
   `not_after`/`environment` are still accepted.
   **Rollback protection survives restarts**: the highest applied `seq` is
   persisted as `<TABLES_CACHE_DIR>/seq` and loaded before the first sync, so
   an older validly signed bundle is refused even when nothing is applied
   yet. Without `TABLES_CACHE_DIR` a restarted decide accepts any validly
   signed, unexpired bundle once (set the cache dir in production). The
   publisher re-signs an unchanged bundle once half of its 7-day validity
   has passed.
3. **Swap**: only after everything verified, the tables snapshot and the
   published policy set are swapped in back to back (two atomic pointers;
   no request ever sees a half-written table). A site listed in the bundle is
   served from it; any other site keeps the per-site control-plane pull.
4. **Keep last good**: any failure (store down, bad signature, tampered file,
   older seq, broken JSON) logs `tables: sync failed, keeping the current
   bundle` and changes nothing.
5. **Follow**: a `TABLES_CHANNEL` message carrying a seq above the current one
   triggers a sync (measured ~10 ms from publish to live against MinIO +
   Redis); the poll every `TABLES_POLL_INTERVAL` (a conditional GET) catches
   missed messages.

`seq` is the publish time in milliseconds (never below the previous + 1), so
several control replicas need no coordination. Tests:
`go test -race ./internal/tablesync/` (unit, a cross-language fixture written
by the control plane's publisher, and `TestIntegrationMinIORedis`, which
starts MinIO and Redis in Docker, also runs the real `fencepost-control
tables publish` when `uv` is installed, and is skipped without Docker or with
`-short`; `TABLES_IT_MINIO_IMAGE` picks the MinIO image).

## Tracing (OpenTelemetry)

Opt-in, same design as the control plane (`apps/control/.../services/telemetry.py`):
set `OTEL_EXPORTER_OTLP_ENDPOINT` and decide exports OTLP/HTTP spans with
`service.name=fencepost-decide`, `service.version` (build arg `VERSION`,
`-ldflags -X …/internal/telemetry.Version=`) and `deployment.environment`;
`OTEL_RESOURCE_ATTRIBUTES` adds more. Code: `internal/telemetry`.

| Span | Attributes |
|---|---|
| `decide.evaluate` (root of `POST /v1/decide`, or child of an incoming `traceparent`) | `site`, `family`, `verdict`, `score`, `verified`, `fastpath` (always `false` — the SDK fast path never reaches decide), `mode`, `reason`, `status`, `challenge_required`, `charge.outcome` |
| `license.verify` — child of `decide.evaluate` (JWT) and root of `GET /v1/license` (key → entitlement) | `license.method` (`jwt`/`key`), `outcome`, `site`, `plan`, `tables` |
| `tables.reload` | `trigger` (`sighup`/`mtime`/`manual`), `path`, `previous_version`, `version`, `families`, `search_engines`, `outcome` |
| `events.ship` (one per flushed batch, events and ledger sinks) | `batch.size`, `sink` (`clickhouse`/`kafka`/`both`/`memory`), `table` |

**Sampling** is `ParentBased(ratio)` with the ratio from
`OTEL_TRACES_SAMPLER_ARG`, default **0.01**: a decision costs ~15 µs
in-process (`go test -bench DecideTracing ./internal/api/`), a recorded span adds
several µs plus export bandwidth, and decisions are highly repetitive — 1 %
gives a representative latency/verdict sample for ~1 % overhead. The rare
operational roots `tables.reload` and `license.verify` are always recorded.

**Cost.** Disabled: the router is built without the span middleware, every
other call site is guarded by a nil check, allocations per decision are
identical to an untraced build. Enabled but not sampled: +5 allocations
(~190 B) per decision for the span start and sampling decision. Export is
batched in the background with a bounded queue (2048 spans, drops on
overflow); a slow or dead collector never slows or fails a decision, and its
errors are logged at most once a minute. A malformed endpoint is logged and
decide boots untraced.

## Docker

```sh
docker build -t fencepost/decide .
docker run -p 8080:8080 fencepost/decide
```
