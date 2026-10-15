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
| `POST /v1/events` | Bearer license JWT | Fire-and-forget event batch → 202 (ClickHouse async insert or in-memory ring). Accepts a bare array or the SDK envelope `{"events":[...]}`; SDK rows are mapped to the `events` columns (raw IP → /24 or /48 prefix, UA → hash), `site_id` is pinned to the license, `referer_host` is reduced to a bare host and `sample_rate` clamped (`internal/events/normalize.go`) |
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
| `WBA_EXTRA_ORIGINS` | unset | Extra Web Bot Auth key-directory origins, comma-separated: `https://origin` (verifies as family `wba:<host>`, purpose agent) or `https://origin=family_id` |
| `WBA_DISABLED` | unset | Any value switches Web Bot Auth verification off |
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

### Web Bot Auth (signed bots)

Layer 1 also verifies **Web Bot Auth** (WBA): HTTP Message Signatures
(RFC 9421) made with Ed25519 keys the operator publishes in a key directory
(IETF webbotauth drafts `draft-meunier-web-bot-auth-architecture` and
`draft-meunier-http-message-signatures-directory`). OpenAI signs its agent
traffic this way. A valid signature proves the operator regardless of the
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
`wba_origins`, else a built-in per-operator default — currently OpenAI →
`https://chatgpt.com`), plus `WBA_EXTRA_ORIGINS`. When an origin vouches for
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
response's own signature is not verified (trust = HTTPS + allowlist). Nonces
are not tracked (no replay cache; `created`/`expires` bound the window).
Component parameters other than `;key` (`sf`, `bs`, `req`, `tr`, `name`) are
unsupported → invalid. The OpenAI origin default is taken from OpenAI's
published bot docs; set `wba_origins` in the tables to override.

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
