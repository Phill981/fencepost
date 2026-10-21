# Security overview

Fencepost is a hosted AI-scraper filtering service. This document describes how it is built and what it stores,
loosely following the SOC 2 Trust Services Criteria (security, availability, confidentiality, privacy).
**Fencepost holds no SOC 2 report or other certification.** Every statement below either names the file that
implements it or is marked **Policy** (a process we commit to, not enforced by code) or **Plan** (not in place
yet). What is missing for a real SOC 2 audit is listed in [gap-analysis.md](gap-analysis.md).

Related documents: [access-control.md](access-control.md) · [incident-response.md](incident-response.md) ·
[vulnerability-management.md](vulnerability-management.md) · [business-continuity.md](business-continuity.md) ·
[../legal/dpa-template.md](../legal/dpa-template.md)

## Architecture

| Component | What it does | Code |
| --- | --- | --- |
| SDKs (Node/Next.js, Python/ASGI, Go, Ruby/Rack, PHP/PSR-15, Cloudflare Worker template) | Run inside the customer's app. Extract a few request facts, ask the decision API, enforce the verdict, report sampled events. Open source, fail-open. | `packages/sdk-*` |
| Decision API (`decide`, Go) | Hot path: scores a request 0–100, applies the site policy in memory, returns a verdict. Issues license JWTs, ingests events. No database on the request path. | `services/decide` |
| Scorer (Python) | Optional: consumes events from Kafka/Redpanda, writes them to ClickHouse and builds shared reputation in Redis. | `services/scorer` |
| Control plane (FastAPI) | Tenants, users, sites, keys, policies, alerts, billing, audit log; internal API for `decide`. | `apps/control` |
| Dashboard (SvelteKit SPA) | Customer UI and public docs/status pages. | `apps/dashboard` |
| Stores | Postgres (control plane; SQLite in development), ClickHouse (events, ledger), Redis (counters, reputation), Redpanda/Kafka (optional event stream). | `infra/`, `sim/docker-compose.yml` |

There is no CDN or DNS proxy: the customer's traffic never routes through Fencepost, only request metadata does.

## Data flow

1. A visitor requests a page on the customer's site. The SDK checks the route against its configured patterns;
   requests outside them are not processed at all.
2. The SDK tries a local fast-path decision from the cached bot tables. Otherwise it calls `POST /v1/decide`
   with a hard 25 ms deadline, sending: IP, User-Agent, a few headers (`accept*`, `referer`, `sec-fetch-*`,
   Web Bot Auth and pay-per-crawl headers), path without query, method, challenge token. (SDK READMEs, "The six
   behaviours".)
3. `decide` scores the request using in-memory tables and short-lived counters (Redis or memory) and returns a
   verdict. Nothing about the request is written to disk on this path.
4. The SDK posts a sampled batch of event rows to `POST /v1/events`. `decide` rebuilds each row from a column
   allowlist before it is queued: IP → /24 or /48 prefix (re-derived for every producer), User-Agent → 64-bit
   keyed HMAC-SHA-256 pseudonym, Referer → cross-site host only, `site_id` → the license's site, unknown
   fields and non-object rows dropped (`services/decide/internal/events/normalize.go`). These rows never feed
   shared reputation; only decide's own per-decision evidence does ([threat-model.md](threat-model.md)).
5. Rows go to ClickHouse (directly or through Kafka and the scorer). The control plane reads them to render the
   dashboard.

## What is stored, and for how long

| Data | Store | Retention | Source |
| --- | --- | --- | --- |
| Event rows (IP prefix, UA hash, route, verdict, family, score, referer host, sample weight) | ClickHouse `events` | 30 days (TTL) | `infra/clickhouse/001_events.sql` |
| Hourly counts per site, family, verdict (no personal data) | ClickHouse `events_hourly` | 13 months (TTL) | `infra/clickhouse/001_events.sql` |
| Pay-per-crawl ledger (no IP, no UA) | ClickHouse `crawl_ledger` | 400 days (TTL) | `infra/clickhouse/004_crawl_ledger.sql` |
| Per-IP rate counters, per-site-and-IP behaviour counters, per-JA4 counters | Redis or memory | 2 min – 1 h | `services/decide/internal/{ratelimit,behaviour,ja4}` |
| Shared reputation per IP prefix / JA4 | Redis | 6 h | `services/scorer`, `services/decide/internal/reputation` |
| Users (email), orgs, memberships, sites, policies, alert rules and destinations, audit log | Postgres | Until deleted | `apps/control/src/fencepost_control/models/__init__.py` |
| API keys, management tokens, report-share tokens | Postgres | Until revoked (management tokens: 90 days by default, enforced); **SHA-256 hash only** | `apps/control/src/fencepost_control/services/security.py` |
| Dashboard sessions (user agent, timestamps) | Postgres `user_sessions` | Until expiry (14 days) or logout; **SHA-256 hash** of the session secret only | `apps/control/src/fencepost_control/services/sessions.py` |
| TOTP secret, recovery codes | Postgres `users`, `mfa_recovery_codes` | Until MFA is disabled; secret Fernet-encrypted, codes SHA-256 | `apps/control/src/fencepost_control/services/mfa.py` |

The raw IP address and User-Agent string are never written to the analytics store. They exist only in memory
during the decision, and as part of short-lived Redis counter keys.

## Encryption

- **In transit, SDK → decision API:** every SDK defaults to `https://api.fencepost.dev`.
- **In production: TLS terminates at [reverse proxy / load balancer], to be configured.** The services listen on
  plain HTTP; the dashboard's nginx (`apps/dashboard/nginx.conf`, `sim/nginx.conf`; nginx-unprivileged, uid
  101) listens on port 8080. No TLS configuration is in the repository; the Coolify deployment terminates TLS in
  Coolify's proxy and sends HSTS from nginx.
- **Session cookies** are HttpOnly, `SameSite=Lax`, `Path=/` without `Domain`, and with
  `FENCEPOST_ENVIRONMENT=production` also `Secure` with the `__Host-` name prefix
  (`apps/control/src/fencepost_control/api/auth.py`). The cookie only carries a signed session id; the session
  is stored server-side and checked on every request, so logout (or "log out everywhere") invalidates copies
  of the cookie (`services/sessions.py`).
- **Internal traffic** (decide ↔ control plane, ClickHouse, Redis, Kafka): not encrypted in the repository's
  configuration; in the Coolify deployment every store is reachable only on the stack's own Docker network
  (`deploy/coolify/docker-compose.yml`, `expose` only). Redis requires a password (`REDIS_PASSWORD`);
  ClickHouse has one user per role: `fp` for the control plane (SELECT + ALTER DELETE), `fp_ingest` for decide
  and the scorer (INSERT, plus SELECT on the six `events` columns the hourly rollup view reads), the admin only for the init script (`infra/clickhouse/init-schema.sh`).
  Redpanda has **no authentication** (its clients have no SASL settings yet); the network is its only access
  control. TLS between services: **Plan**.
- **At rest:** **Plan** — no disk or database encryption is configured in the repository; to be provided by
  encrypted volumes at the hosting provider.
- **Secrets at rest:** API keys and tokens are stored as SHA-256 hashes; the plaintext is shown once at creation.

## Browser hardening

- Every page the dashboard build writes (website pages and the SPA shell) carries a Content Security Policy
  as a meta tag: `script-src 'self'` plus the sha256 of exactly the page's own inline scripts, `connect-src`
  limited to this origin, the control plane and the decision API, `object-src 'none'`, `base-uri 'self'`
  (`apps/dashboard/src/lib/csp.ts`). nginx adds `frame-ancestors 'none'`, `form-action 'self'`, HSTS,
  `X-Frame-Options`, `nosniff`, `Referrer-Policy` and `Permissions-Policy` on every response, through one
  snippet included in every location (`apps/dashboard/nginx-headers.conf`); the `/r/<token>` preview from the
  control plane gets its own policy that allows only its redirect script. An e2e check fails on any
  `securitypolicyviolation` (`tests/e2e/specs/csp.spec.ts`). Styles still allow `'unsafe-inline'`.
- Links in the docs and legal texts (`[label](href)`) render only for `https:`, `mailto:`, anchors and paths
  on the site; the admin API refuses other targets in legal drafts and link markup in company values
  (`apps/dashboard/src/lib/docs/inline.ts`, `services/legal.py`).
- The trailing-slash redirect in nginx captures only plain path characters, so `/%5Cevil.com/` cannot become
  `Location: /\evil.com`.

## Tenant isolation

- Every control-plane request resolves the caller's role in the organisation that owns the requested site
  (`apps/control/src/fencepost_control/api/deps.py`).
- Every event is pinned to the site of the license that posted it (`normalize.go`), and one tenant's rows
  cannot fail another tenant's insert (column allowlist, per-site retry).
- Shared reputation only stores aggregate scores per network identifier, is built only from decide-authored
  evidence and needs agreement from several sites with a per-site cap; trust model and residual (sybil) risk
  in [threat-model.md](threat-model.md).
- JA4 UA-rotation counters are scoped per site and source network; Web Bot Auth signatures are bound to the
  site's registered domains.

## Availability

The core availability property is **fail-open**: if anything in Fencepost fails, the customer's site keeps
serving, unfiltered. See [business-continuity.md](business-continuity.md).

## Known weaknesses (honest list)

- Development defaults for `FENCEPOST_SECRET_KEY`, `FENCEPOST_JWT_SECRET` and `FENCEPOST_INTERNAL_TOKEN` are
  shipped in code. Control plane and `decide` refuse to start with them (or with an empty value) unless
  `FENCEPOST_ENVIRONMENT` is `dev` or `test`. Both fail closed: the control plane defaults to `production`
  when the variable is missing, and `decide` treats an unset environment as `production` whenever
  `CONTROL_URL` is set; production sets `FENCEPOST_ENVIRONMENT=production` on both anyway.
- Outside dev/test the control plane also refuses to start without `FENCEPOST_METRICS_TOKEN` (while metrics
  are on) and without a billing setup (Stripe key + webhook secret, or `FENCEPOST_BILLING_OFFLINE=1`, under
  which FakeStripe sells nothing and `/webhooks/stripe` refuses every event).
- License JWTs (24 h) are revocable within about 5 minutes (key-hash re-check against the control plane,
  fail open while it is unreachable); tokens minted before the `kh` claim existed are not.
- `decide`'s abuse limits on `/v1/license` and `/v1/events` count per process, and the per-IP license
  limit trusts forwarded headers (chi `RealIP`). See [threat-model.md](threat-model.md).
- `/internal/v1/entitlements` takes the key only in the `X-Fencepost-Key` header (or its hash in
  `X-Fencepost-Key-Hash`); the old `key` query parameter is gone.
- Rate limits (sign-in per IP and per email, second factor per user, API per session/token) count per
  process unless `FENCEPOST_REDIS_URL` is set; with several replicas and no Redis the effective limit is
  that many times higher. Behind a proxy, `FENCEPOST_TRUSTED_PROXY_HOPS` must be set or every client shares
  the proxy's IP bucket. Ten wrong second-factor codes in a day pause code sign-in for that account for
  the rest of the day and email it; there is no lockout for sign-in links beyond the rate limits.
- CSRF protection (`apps/control/src/fencepost_control/middleware.py`) relies on a session-bound token plus an
  `Origin`/`Sec-Fetch-Site` check. A request with neither header from a non-browser client is only stopped by
  the token, which is the intended design; it does not protect against an XSS on a trusted origin.
- Two-factor authentication (TOTP) is optional per user; an owner who has it can require it for the whole
  organisation (grace period none / 7 / 14 days, `services/org_mfa.py`). After the deadline a member without
  TOTP is refused with 403 `org_mfa_required` on every org-scoped API call and the dashboard shows only the
  enrolment screen; management tokens are not affected. The TOTP secret is encrypted with a key derived from
  `FENCEPOST_SECRET_KEY`; rotating that key disables every enrolled authenticator. No SSO/SAML/OIDC.
- Management tokens created before expiry was introduced have no expiry; there are no scopes (a token acts
  with admin rights in its organisation).
- Data deletion (`apps/control/src/fencepost_control/services/dataops.py`) deletes ClickHouse rows with
  asynchronous mutations; completion is not tracked by the control plane (check `system.mutations`). Backups
  are not covered because none are configured in the repository. Short-lived Redis counters are not purged;
  they expire within minutes to 6 hours.
- Data-subject requests (`services/dsr.py`) can only match a visitor by network (/24 or /48), the only form
  stored, so a request may also hit other visitors behind the same network; the owner sees the counts first.
  Rows are removed with ClickHouse lightweight `DELETE` in the site's own region; `crawl_ledger` and
  `features` rows are matched through the request ids of the matching events, so ledger rows older than the
  30-day event TTL cannot be found. The receipt is kept in the org's audit log and holds the network.
- No external penetration test has been done.
- `FENCEPOST_OPEN_DASHBOARD=1` (dashboard-compat API without a session) exists only as a pytest fixture; the
  control plane refuses to start with it outside `dev`/`test`, and no lab or deployment sets it.
- Sign-up stores one `legal_consents` row per accepted document (version, time, /24 or /48 IP prefix, sha256 of
  the user agent, source); the raw IP is never stored. Operator access (`users.is_admin`) is granted only from
  `FENCEPOST_ADMIN_EMAILS` in the operator's environment.
