# Threat model: decision API and shared reputation

Scope: `services/decide` (hot path, license issuance, event ingestion, table sync) and `services/scorer`
(shared reputation). The SDKs, control plane and dashboard have their own notes in
[security-overview.md](security-overview.md). This page lists who can send what, what each input may
influence, and the residual risks that remain after the 2026-10 security audit fixes.

## Actors and trust

| Actor | Authenticates with | Trusted for |
| --- | --- | --- |
| Anyone on the internet | nothing | `GET /healthz`, `GET /v1/license` (with a key guess) |
| A tenant (customer site, its SDK, or anyone holding its secret key / license JWT) | secret key → 24 h license JWT | its own site's decisions and analytics; **nothing** that affects other tenants |
| A crawler / visitor of a tenant's site | nothing (forwarded by the SDK) | nothing; everything it sends is data |
| A crawler operator with a Web Bot Auth key directory on the allowlist | Ed25519 signature | its identity, on the sites whose domain it signed for |
| The control plane | `INTERNAL_TOKEN` | entitlements, policies, signed table bundles |
| Decide itself | — (process boundary; the Kafka topic is internal) | reputation evidence |

A tenant fully controls every field of `/v1/decide` and `/v1/events` bodies: IP, User-Agent, headers, path,
JA4, h2 fingerprint, authority. Decide treats them as claims about the tenant's own traffic: they may change
the tenant's own verdicts and analytics, and are only allowed to influence other tenants through the bounded
mechanisms below.

## Inputs and what they may influence

| Input | May influence | Guard |
| --- | --- | --- |
| `/v1/decide` body | the tenant's own verdict | fail-open; path normalised before every path rule (`policy/path.go`) |
| `ja4` field | own JA4 signals; per-site, per-network UA-rotation counter | `ja4.Valid` (≤ 64, `[a-z0-9_]`); counter keyed `site:prefix:fnv64(ja4)` (`ja4.RotationKey`) |
| `authority` + Web Bot Auth headers | the verified identity on this site | `@authority` must be a registered domain (license `domains` claim); ≤ 5 min validity; one-time nonce (Redis `SET NX`) |
| `crawler-*-price` headers | a charged allow | only with a *bound* signature (nonce + request target + registered authority); IP-range-verified → 402 `SignatureRequired` |
| `/v1/events` rows | the tenant's own analytics rows only | column allowlist, every column re-derived (`events/normalize.go`); ≤ 5000 rows/batch, per-site token bucket; per-site retry on a rejected insert; never reputation |
| Decide's decisions (evidence) | shared reputation of the region | see below |
| `GET /v1/license` key | one control-plane lookup | shape check, hashed bounded LRU, singleflight, per-IP and global miss budgets |
| Table bundle in object storage | bot tables and published policies | Ed25519 manifest signature, SHA-256 per file, `seq` monotonic across restarts (`<cache>/seq`), `not_after`, `environment` |

## Shared reputation (layer 5)

Reputation is the one place where one tenant's traffic changes another tenant's verdicts: a bad IP prefix or
JA4 on site A adds up to +20 to unresolved requests from it on site B (same data region).

**Which fields may influence it.** Only decide-authored evidence: one record per `/v1/decide` decision on
unverified traffic, with `site_id` from the license, the request's /24 or /48 and JA4, and decide's own
conclusion (`bad`: score before any reputation signal ≥ 60; `hard`: bad and verdict block/limit). Rows a
tenant posts to `/v1/events` — with any `score`, `verdict`, `sample_rate`, `ip_prefix` or `ja4` — never feed
it.

**How decide-authored evidence is distinguished.** Evidence travels on the region's Kafka topic with the
message header `fp-kind: evidence`. Only decide's producer sets headers; a `/v1/events` row is published as a
headerless message whatever its JSON says. The scorer routes by header: headerless → ClickHouse insert,
never reputation; evidence → reputation, never inserted. Producing to the topic is limited to the internal
network (as it already was for inserts).

**What a tenant can still do.** It chooses the IP / JA4 of its own `/v1/decide` calls, so it can make decide
conclude "bad" about any identifier. Therefore:

- each site's contribution per identifier is capped at 50 decayed decisions;
- an identifier's reputation stays 0 until `REP_MIN_SITES` (default 3) distinct sites reported bad evidence;
- with honest traffic from many sites the published value is roughly the share of sites that see the
  identifier as bad, not a share of request volume.

**Residual risk: sybil tenants.** An operator with three or more sites (free sign-ups) can still condemn an
identifier that no honest site sees much of. Effect bound: +20 at most, only for requests still in the
unsure band after the cheaper layers, decaying with a 2 h half-life once the evidence stops. Possible future
hardening: count sites per organisation (not per site), weight by plan or account age, or require evidence
from sites of different organisations; none is implemented.

## Other residual risks

- **Per-instance limits.** The `/v1/license` per-IP budget, the global miss budget and the `/v1/events`
  per-site budget are per decide process. N instances allow N times the rate. The per-IP limit uses the
  address after chi's `RealIP`, which trusts `X-Forwarded-For` / `X-Real-IP` from any client: a client
  forging those rotates its bucket. The global miss budget is the hard bound on control-plane load.
- **Revocation latency.** A revoked key's license JWTs are refused within 5 minutes (background re-check by
  key hash), or later while the control plane is unreachable (fail open). Tokens minted before the `kh`
  claim existed stay valid until they expire (≤ 24 h after the upgrade).
- **Sites without registered domains** verify Web Bot Auth signatures without authority binding (identity
  only; never billable). A signature lifted from another site can make a crawler appear verified there.
- **Nonce-less signatures** cannot be replay-checked; they prove identity for their ≤ 5 min window but are
  never billable.
- **Tables without `TABLES_CACHE_DIR`**: a restarted decide has no persisted `seq` floor and accepts any
  validly signed, unexpired bundle once. Manifests from older publishers (no `not_after`) never expire.
- **Event rows are tenant claims.** A tenant can still write misleading analytics about its own site; the
  schema-shaped `ua_hash` is an opaque client value. Nothing outside the tenant's own dashboard reads them.
- **`ua_hash` is a keyed pseudonym** (HMAC-SHA-256 with `UA_HASH_KEY`, default derived from the JWT
  secret): whoever holds the key can test a guessed User-Agent.
