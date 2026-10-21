# Fencepost — Build TODO

Tick items as they land. Phases follow §10 of the build plan.

## Product gaps before a public launch (not deployment-related)

Identified 2026-10-15. The backend for most of these exists; what is missing is mostly the customer-facing flow.

- [x] Sign-up and login UI: the control plane has magic-link + GitHub OAuth, but the dashboard has no login, sign-up or logout screen (it only runs in open lab mode)
  - /login, /signup, /login/verify (single-use links, expired/used states), logout in the user menu, auth guard with same-origin `next=`, `GET /auth/config`, dev-only `dev_link`
  - [x] Production-grade registration (owner spec 2026-10-20): step 1 account (business email normalised incl. IDN, throwaway domains refused, first/last name, terms + privacy consent rows with version/time/IP prefix/UA hash, newsletter opt-in off by default, GitHub with consent) → link creates the user → step 2 company (name, website = first site, country with search, VAT format check per country without VIES, role, size, goals, heard-about) → step 3 setup + plan; two-column auth screens with progress, inline validation, resend cooldown, change-email; `/auth/me` profile + `is_admin`; Settings Profile/Company; `FENCEPOST_ADMIN_EMAILS` admin bootstrap; export includes profile + consents (apps/dashboard/README.md "Sign-in and onboarding", apps/control/README.md "API overview")
  - [x] Settings account area (owner spec 2026-10-20): section nav; profile with initials avatar and heard-about; email change by a 15-minute single-use link to the new address with a notice to the old one (rate limited, taken addresses not revealed); sessions with device + IP network, sign out one / all others; notification preferences; language (emails and app) + time zone used for dates; JSON export of the own account; delete my account with the last-owner guard, ownership transfer and typed confirmation; en + de (apps/dashboard/README.md "Settings: the account area")
    - [ ] The email-change emails are English only (German once the email templates follow the recipient's locale)
  - [x] No demo paths: the (app) shell never renders without a session (no mock fallback at runtime, no open lab mode in the lab/e2e/deploy; `FENCEPOST_OPEN_DASHBOARD` is a pytest fixture refused outside dev/test), no seeded demo login (the lab org's owner comes from `FENCEPOST_ADMIN_EMAILS`), website CTAs are Sign in / Get started
  - [x] Resend for real: senders from env (`FENCEPOST_EMAIL_FROM`, `FENCEPOST_ALERT_FROM`, `FENCEPOST_EMAIL_REPLY_TO`), timeouts, idempotency keys, retries with backoff, key never logged, `fencepost-control emails send-test`, `apps/control/.env.example`, `.env` read by `pnpm dev:split` and the sim lab
  - [x] German sign-up confirmation email (every email is German and English, see below)
- [x] Onboarding flow: create org -> create site -> get key -> install snippet -> "first event received" check
  - [x] First-login tour of the dashboard: spotlight + coach-mark cards across every screen, once per account (`users.tour_completed_at`, `POST /auth/tour`), replay from the user menu; keyboard, reduced motion, live announcements (apps/dashboard/README.md "First-login tour")
- [x] Billing UI: plan upgrade / Stripe Checkout from the Billing screen (today only a portal link), trial countdown wired to real data — offline FakeStripe Checkout + Customer Portal through the real webhook path; going live = keys + prices (apps/control/README.md "Going live with Stripe"). Still open: billing overage through Stripe (meter counts all decisions, see README)
  - [x] Choosing a plan leads into the purchase flow: pricing buttons → `/signup?plan=` (intent stored server-side as `orgs.intended_plan`) or `/billing?checkout=` when signed in; onboarding ends with a Plan step (checkout for Starter/Agency, Growth = the trial, deferred); cancel/decline/subscribed cases have no dead end (apps/dashboard/README.md "Choosing a plan")
- [x] GTM pricing model (owner strategy 2026-10): Free 0 € / 50k requests monitor-only, Starter 29 € / 500k, Growth 149 € / 5M, Agency from 399 € / 15M; overage 12 € per additional 1M (pro-rated, fail-open), pay-per-crawl commission 15 %; `scale` → `agency` (migration + legacy alias); one feature matrix in `services/plans.py` enforced server-side (402 `plan_required`, free policies served monitor-only to decide) and rendered by pricing, onboarding, Billing, terms and upgrade hints on every gated screen (apps/control/README.md "Plans")
  - [ ] Stripe products for the new prices + migrating live `fencepost_scale_monthly` subscriptions (manual, needs the Stripe account)
  - [ ] Pay-per-crawl settlement that actually takes the 15 % commission (see Phase 6: stage 0 receipts/statements done, stages 1–2 open)
  - [ ] Agency SLA and dedicated EU compute exist as copy only; define and provision them before selling Agency
- [x] Settings wired to the API: invite members, change roles, create/revoke management tokens (UI is display-only)
- [x] Alerts screen wired to alert-rule CRUD and destinations (incl. Slack) end to end
  - [x] System alerts (low confidence, digest, anomaly, content theft) to Slack/destinations: per site on the Alerts page, the owner email and/or any destination; email keeps the per-user notification preferences (apps/control/README.md "System alerts to destinations")
  - [x] Generic webhook destination: signed JSON (`fencepost.alert.v1`, HMAC-SHA256 + timestamp), secret shown once + rotate (24 h overlap), retries with backoff, delivery log, test send, SSRF guard at connect time (docs `/docs/alert-webhooks`, apps/control/README.md "Alert webhooks")
    - [x] Durable retry queue: `webhook_outbox` rows written with the alert, a lease-based worker on every replica (`FOR UPDATE SKIP LOCKED` on Postgres), backoff with jitter up to 8 attempts / 24 h, crashed-worker reclaim, pruning, queue state in the delivery log (apps/control/README.md "Durable delivery queue")
    - [ ] Slack destinations through the same queue (they still post inline, without retries)
  - [x] Slack messages in the org owner's language (de/en), like the emails
  - [x] `/slack/action` confirmation pages in the org owner's language (de/en), `Accept-Language` as fallback
- [ ] Security hardening: CSRF protection for the session cookie, rate limits on login/magic-link and the management API, secure cookie flags, dependency scanning in CI, an external pen test
  - [x] Refuse to start outside dev/test with the default secrets (FENCEPOST_SECRET_KEY, FENCEPOST_JWT_SECRET, FENCEPOST_INTERNAL_TOKEN)
  - [x] Constant-time comparison for the internal token
  - [x] decide sends the SDK secret key in `X-Fencepost-Key` instead of a query parameter
  - [x] Drop the deprecated `?key=` fallback on /internal/v1/entitlements (decide sends `X-Fencepost-Key`)
  - [x] Control-plane auth audit (2026-10-21, apps/control README + docs/security/access-control.md): FakeStripe never accepts webhooks outside dev/test (per-deployment fake secret, production needs Stripe keys or `FENCEPOST_BILLING_OFFLINE=1`); fail-closed `FENCEPOST_ENVIRONMENT` default `production`; admin role on dashboard policy/key/override writes + lint test over all non-GET dashboard routes; validated alert-rule destinations and a guarded Slack client; management tokens never mint tokens or change people; adding a member only invites; GitHub OAuth state + PKCE and a confirm step for foreign sign-in links; site status not writable; metrics token required, API docs dev-only, security headers, admin-origin check; email change re-auth; TOTP replay-safe claims + daily lockout with notice; single-use confirmation tokens; device labels instead of User-Agents, session/audit retention
  - [ ] Management-token scopes (read-only, policy, sites, billing) instead of one admin-equivalent scope; tokens today cannot create tokens or change people, but can do everything else an admin can
  - [ ] Legal-consent retention: delete `legal_consents` 3 years after the account is deleted (policy in docs/security/access-control.md, not automated)
  - [x] CSRF protection: global middleware, trusted Origin + session-bound `X-CSRF-Token` on every cookie-authenticated mutation (Bearer, internal, Stripe/Slack signed endpoints exempt); dashboard client sends it
  - [x] Rate limits: sign-in per IP and per email, second factor per user, API per session/token (Redis or in-memory, 429 + Retry-After)
  - [x] Cookie flags: HttpOnly, SameSite=Lax, Path=/, Secure + `__Host-` prefix in production
  - [x] Server-side sessions: logout invalidates a copied cookie, "log out everywhere", session list/revoke
  - [x] Management tokens expire (90-day default, "never" explicit), enforced on every request
  - [x] TOTP MFA for users (enroll + QR, recovery codes, required at every sign-in path); dashboard has the sign-in code step
  - [x] MFA enrolment screen in Settings: QR + manual key, verify, recovery codes shown once (copy/download), new codes, turn off
  - [x] Org-wide "require MFA": owner with TOTP turns it on (grace none / 7 / 14 days), members without TOTP emailed (en/de), after the deadline the control plane refuses them (403 `org_mfa_required`) on every org-scoped call and the dashboard shows only enrolment; management tokens unaffected; audited; MFA status in the members list (apps/control/README.md "Two-factor authentication")
  - [ ] SSO (SAML/OIDC) — out of scope so far
  - [x] Deletion/export tooling: site purge (ClickHouse in its own region + Postgres), delete org (Stripe cancelled) / user, org export (JSON/ZIP), two-step confirmation, audit, `fencepost-control admin` CLI
  - [x] Search/delete of event rows by IP prefix for data-subject requests: /24 or /48 (address normalised), owner (Settings) + admin panel, per site in its own region, dry-run counts, typed confirmation, lightweight DELETE on events + linked crawl_ledger/features rows, audit + downloadable receipt; honest "no store configured" (apps/control/README.md "Data deletion and export (DPA)")
  - [x] Dependency scanning in CI: pip-audit (all Python projects), `pnpm audit --prod` (high+), govulncheck (Go bumped to 1.26 + fixed modules)
  - [x] `bundle audit` / `composer audit` for the Ruby and PHP SDKs (`scripts/audit-ruby.sh`, `scripts/audit-php.sh`; bundler-audit is a dev dependency), container image scan of every Dockerfile with the official Trivy container (`scripts/scan-images.sh`); CI jobs `audit-ruby`, `audit-php`, `image-scan` (PR/manual only) (docs/security/vulnerability-management.md)
  - [ ] External penetration test (cannot be done in code)
  - [x] Web and infra audit fixes (2026-10-21): no open redirect in nginx's trailing-slash rewrite; a script CSP with per-page hashes on every built page plus an e2e check that fails on any violation on all three hosts; security headers in every nginx location, no-cache HTML/env.js/version.json; nginx-unprivileged stable (port 8080); docs/legal links only https/mailto/anchor/site path (renderer + admin API); Redis password; ClickHouse users per role (`fp` read + delete, `fp_ingest` insert); lab ports on 127.0.0.1; CI read-only token, SHA-pinned actions, Dependabot; vitest 4.1, pillow 13, certifi 2026.10.19 (docs/security/security-overview.md "Browser hardening", docs/deploy/coolify.md §5)
  - [ ] Redpanda SASL: decide (kafka-go) and the scorer (aiokafka) need SASL settings first; until then the stack's network is Redpanda's only access control
  - [x] Alembic `e5b1c8d2f7a3_admin_panel.py`: `legal_documents.material_change` now defaults with `sa.false()` (Postgres refused `sa.text('0')`); the full chain runs up/down on Postgres 16
  - [ ] Styles still need `'unsafe-inline'` in the CSP (Svelte style attributes and transitions)
  - [ ] certifi 2026.10.19 in packages/bots, packages/mcp and packages/sdk-python (PYSEC-2026-4320); pin services/decide's builder to golang:1.26.10-alpine or later (GO-2026-6809; the floating 1.26 tag already has it)
  - [x] Decision API / scorer audit fixes (2026-10, docs/security/threat-model.md): shared reputation only from decide-authored evidence (Kafka header `fp-kind: evidence`), 3-site agreement + per-site cap + bounded scorer memory; `/v1/events` column allowlist (ip_prefix re-derived, keyed ua_hash, ts window), ≤ 5000 rows/batch, per-site budget, per-site insert retry; `/v1/license` key shape check, hashed bounded LRU, singleflight, per-IP + global miss budgets; revocable license JWTs (`kh` claim, 5 min re-check); path normalisation + case-insensitive path rules; JA4 rotation counter per site/network, bounded fingerprint; only bound Web Bot Auth signatures (nonce, request target, registered `@authority`, ≤ 5 min) are billable, IP-verified crawlers get 402 `SignatureRequired`; table bundle `seq` floor persisted, manifest `not_after` + `environment`; decide defaults to production with `CONTROL_URL` (services/decide/README.md)
    - [ ] Count reputation sites per organisation (or weight by plan/account age) to raise the bar for sybil tenants
    - [ ] Expose `case_sensitive_paths` in the policy editor (decide defaults to case-insensitive matching)
    - [ ] Cover the pay-per-crawl payment header in the Web Bot Auth signature check (Cloudflare's rule)
    - [ ] Shared (Redis) budgets for `/v1/license` and `/v1/events` across decide instances; the per-IP license limit trusts forwarded headers
  - [x] SDK security audit fixes (2026-10-21, audit H3/H4/M1/M2-SDK/L3–L6): challenge page escapes its inline config (`<`, `>`, `&`, U+2028/2029) and only returns to a same-origin path in all five SDKs; verdict cache keyed by ip, ua, method and normalised path; client IP without trusted proxies is the socket peer only, platform headers only from the platform's published ranges (`packages/testdata/platform-ranges.json`), a trusted proxy or without a socket, Next.js adapter detects Vercel/Netlify and otherwise sends no IP, legacy `TrustProxy`/`trust_proxy`/`trustProxy` = loopback + private; one path normalisation for decide, `routes` (case-insensitive), cache and events (`packages/testdata/paths.json`); Node license cache `0600`; testbed refuses a live key or a non-loopback listen address unless `TESTBED_ALLOW_PUBLIC=1`; MCP read-only by default, no token over plain http, visitor strings marked; CLI escapes control/bidi characters; Worker template license timeout + bounded boot wait (SDK READMEs/CHANGELOGs, connectivity docs "Proxies and forwarded headers")
    - [ ] Confirm Fly's proxy source ranges on a real Fly machine (`172.16.0.0/12`, `fdaa::/16` in `platform-ranges.json` are from Fly's private-networking docs) and refresh Cloudflare's list before each SDK release
    - [ ] Release the SDKs with the CHANGELOG "Unreleased" entries (behaviour change for installs behind a proxy) and announce it to existing installs
- [x] Install testbed (`apps/testbed`): a Next.js site with the middleware installed that shows every step live — status lights (license, tables, decide, control, events, policy, last error) with a fix per red light, the last 50 decisions via the SDK's new `onDecision` hook, simulated visitors (browser, declared/spoofed GPTBot, ClaudeBot, Googlebot, raw tools, headless-ish, 50-burst, honeypot, asset-starved, paying crawler), `/troubleshoot` with license / decide health + clock skew / decide call / control health / CORS / policy / event round-trip checks; `testbed` service in the sim lab on :8090 (apps/testbed/README.md)
  - [x] A trusted-proxy option in the SDKs: `trustedProxies` (CIDRs, `loopback`, `private`, platform presets `cloudflare`/`vercel`/`fly`/`netlify`) in Node/Next.js, Python, Go, Ruby and PHP, `X-Forwarded-For` walked from the right, one set of test vectors for all (`packages/testdata/client-ip.json`); unset keeps the old rule with a one-time warning; the testbed spoofs through an explicit trust-everything setting; the Worker template reads `cf-connecting-ip` only (connectivity docs "Proxies and forwarded headers")
  - [x] SDK status "stale" (no report for over 10 minutes) next to "connected" and "never seen" on Install, Overview and Portfolio; decide reports every authenticated SDK call per site to `POST /internal/v1/heartbeats` once a minute (`sites.sdk_last_seen_at`)
  - [x] SDK keep-alive: decide `POST /v1/heartbeat` (license JWT, 204); every long-lived SDK pings about every 5 min (±10 %) when nothing else reached decide — unref'd timer / goroutine / asyncio task / thread, 5 s budget, silent failures, opt-out (`keepAlive: false`, `keepalive=False`, `DisableKeepAlive`, `keep_alive: false`); off on its own in edge runtimes, Cloudflare Workers, AWS Lambda / Cloud Functions (Node `status().keepAlive` says why; `keepAlive: true` for edge-sandboxed middleware under a self-hosted `next start`); PHP: `Client::keepAlive()` from cron or a scheduler; install-page hint explains stale on idle serverless/edge sites (SDK READMEs "Keep-alive (idle sites)")
  - [x] Node license fetch budget (10 s, tables included) and a capped backoff for a failed boot license fetch in Node, Python, Go and Ruby (5 s doubling to 5 min, ±20 %; PHP inline 1/2/4/5 min); Python reloads the tables after every successful refresh; chaos test covers the keep-alive and license recovery (docs/perf/README.md "Chaos test")
- [ ] End-to-end browser tests (Playwright) across marketing, dashboard and the sim lab
  - [x] Marketing + dashboard against a real control plane (`tests/e2e`, no Docker): sign-up/onboarding, sign-in states, logout, CSRF, MFA, fake Checkout/portal/dunning, Settings, Alerts, open lab mode; CI job `e2e`
  - [ ] Sim lab (decide + ClickHouse + real SDK traffic) in the browser suite
- [x] Load test of the decision API (p99 target from the plan) and the plan's chaos test (kill the PoP mid-request, SDK must fail open)
  - [x] Open-loop load harness `services/decide/cmd/loadtest` + `scripts/load/run.sh` (realistic mix incl. signed agents; in-process memory stores, real Redis in Docker, Redis paused mid-step); results and an honest machine description in `docs/perf/README.md`
  - [x] Fail-fast Redis breaker (`internal/redisx`, `REDIS_BREAKER_FAILURES`): a frozen Redis no longer costs every decision the full 10 ms budget nor causes a reconnect storm
  - [x] Chaos test `tests/chaos` + `scripts/chaos/run.sh` + CI job `chaos`: Node, Python, Go, Ruby and PHP SDKs against a decide that is SIGKILLed mid-request, hangs, stalls, answers garbage/wrong JSON/500 or resets; fixed: a hanging license API cost every request (Node/Go/Ruby) or the first ones (Python, 5 s) a full wait, and Ruby's decide timeout on a kept-alive connection took 50-230 ms
  - [x] decide hot path against a slow Redis: layer 4-5 lookups run concurrently (6 round trips in series → 2), one `REDIS_HOT_PATH_TIMEOUT` budget per decision (10 ms), go-redis timeouts set explicitly, store warnings rate-limited; slow-store benchmarks in `internal/api` (services/decide/README.md "Hot path and Redis")
  - [ ] Load test on PoP hardware (a Linux host with decide and Redis on one network, load from a second machine); the real-Redis and paused-Redis runs so far are on a shared laptop through Docker Desktop's port forwarder (docs/perf/README.md)
- [x] Table publisher for multiple PoPs (plan: versioned tables to PoPs via object storage + pub/sub): signed (Ed25519) versioned bundles of bot tables + served policies in S3-compatible storage, Redis notification, decide verifies checksum/signature/monotonic seq, swaps atomically, keeps the last good bundle (and a disk cache), polls as fallback; disk bots.json stays the default; `fencepost-control tables keygen|publish|status`, publish on policy/plan/site commits and every 5 min (services/decide/README.md "Table publisher", apps/control/README.md, Coolify guide §10a)
  - [ ] Reputation tables still go through Redis per region (scorer), not through the publisher
- [x] Legal pages: Impressum (required in Austria), terms of service, privacy policy for the website itself — templates at /legal/*, DE + EN, one company object; NOT legal advice
  - [ ] Fill `apps/dashboard/src/lib/legal/company.ts` + `FENCEPOST_COMPANY_*`, resolve every [Prüfen]/[Review] marker, review by an Austrian lawyer (manual)
- [x] Admin panel on its own host (`admin.<domain>`, `/admin`): admin + fresh TOTP (8 h) on the session, admin audit log; live KPIs (users/orgs, activation funnel with cohorts and medians, MRR/ARR/trials/churn/invoices/overage, usage and near-limit orgs, pay-per-crawl ledger + commission, system health and recent errors); users/orgs search, detail and actions (suspend, plan override, trial, sign-in link, sessions, admin flag, two-step delete); legal documents CMS (versioned DE/EN, draft → published, preview, diff, material change, effective date) + company profile; legal-update broadcasts (batched, rate-limited, idempotent, resumable) and the re-acceptance dialog in the app (apps/control/README.md "Admin panel")
  - [ ] Impersonation ("view as user"), deliberately left out of v1
  - [ ] Multi-replica: the legal version / company caches and the log ring are per process, the broadcast worker runs in the process that published (and resumes at startup); move them to Redis / a job queue before running several control replicas. Alert webhooks are already multi-replica safe (the durable queue); the daily/hourly scheduler (`FENCEPOST_ENABLE_SCHEDULER`) must still run on one replica only
  - [ ] Live Stripe: invoices are not mirrored into the database, so the revenue view shows invoice counts only in test mode
- [x] German-language UI and docs (the plan's DACH angle)
  - typed en/de catalogue + parity test, locale switch, Intl formatting, every product/auth/invite/FakeStripe/marketing screen, docs shell + getting started; reference docs bodies English with a note (apps/dashboard/README.md "Languages")
  - [x] German bodies for every reference docs page (German words laid over the English page, code untouched; apps/dashboard/README.md "Docs in German")
  - [x] Server-sent texts: refusals carry stable `code` + `params` next to the English `detail`; alert kinds, rule descriptions, history, benchmark reasons/lists, plan gates, FakeStripe errors worded in the dashboard (apps/dashboard/README.md "Languages")
  - [x] German transactional and notification emails: every template in `en/` + `de/`, per-locale dates/numbers/money, recipient language from `users.locale` / request locale / `Accept-Language` (apps/control/README.md "Emails")
  - [x] `users.locale` + `PATCH /auth/me {locale}`; the language switch is saved on the account and wins at sign-in
  - [x] Language leak sweep in e2e: every route in German and English, untranslated keys and words of the other language fail (`tests/e2e/specs/i18n.spec.ts`, `i18n.admin.spec.ts`)
- [x] Transactional email templates (magic link, invite, digest, alerts) designed for real sending — Jinja2 HTML + text, shared layout, preview CLI, snapshot tests; plus sign-up confirmation, payment failed, invoice paid, trial ending
  - [x] One-click unsubscribe for notification emails (`List-Unsubscribe` + `List-Unsubscribe-Post`, `email_suppressions`, `/unsubscribe` page, Settings → Profile toggle)
  - [x] Finer per-user notification preferences (per alert kind): `notification_preferences` per kind (alert rules, scans, digest, trial reminder), enforced by the notification sender and the trial-ending path; one-click `List-Unsubscribe` still means all; `/unsubscribe` links to Settings → Notifications (apps/control/README.md "The user's own account")
- [x] Accessibility audit of dashboard and marketing site
  - axe-core WCAG 2.2 AA sweep of every route, both themes, both languages, in the e2e job; fixes: contrast tokens, skip links, focus traps, keyboard menus/tabs, row buttons, live regions, motion pause (apps/dashboard/README.md "Accessibility")
  - [ ] Manual screen-reader pass (VoiceOver/NVDA) and an external audit; automated checks catch only part of WCAG

## Phase 0 · Foundations

- [x] Monorepo scaffold: folder per component, pnpm workspace, uv projects, Go module
- [x] Private GitHub repo created and pushed
- [x] Local dev infra: docker-compose with Postgres 16, Redis 7, ClickHouse, Redpanda
- [x] CI: GitHub Actions (lint + test per component)
- [x] Design tokens as a single CSS file (off-white / charcoal / sage accent)
- [x] Visual redesign v2 of the whole web app (marketing, auth/onboarding, docs, dashboard) on the same palette: layered surfaces, Inter-only labels, icon sidebar + top bar, pill controls, motion (`apps/dashboard/DESIGN.md`). Left open: the landing-page tour screenshots (`static/tour`) still show the v1 dashboard until `tests/e2e/support/tour-shots.mjs` is re-run against the sim lab
- [ ] Hetzner + Fly.io accounts and app skeletons (manual — requires account signup)
- [x] Production deployment on Coolify (Hetzner): one Docker Compose resource (`deploy/coolify/`), production Dockerfiles for all services (bot catalog baked in, Alembic + catalog-only seed on start, decide healthcheck, ClickHouse image with schema + backup disk, dashboard nginx), GHCR images on tags, German step-by-step guide `docs/deploy/coolify.md`
- [ ] Domain registration + trademark search (manual)
- [ ] npm org `@fencepost`, PyPI names reserved (manual)
- [x] OpenTelemetry wiring (control plane, scorer and decide; opt-in; Jaeger in the sim lab). Grafana Cloud export when hosting exists

## Phase 1 · Detect (layers 1 + 2)

- [x] `packages/bots`: hand-written bot-family JSON for top AI operators (UA tokens, purpose, verify method, doc links)
- [x] `packages/bots`: daily updater job that pulls published IP ranges, diffs, versions the table
- [x] `services/decide`: Go decision API — `POST /v1/decide` with UA/IP/ASN scoring (layers 1–2), policy evaluation, verdict + score + family
- [x] `services/decide`: `GET /v1/license` (license JWT), `GET /v1/tables/<version>`, `POST /v1/events`
- [x] `services/decide`: in-memory versioned tables with hot reload; Redis rate counters
- [x] `packages/sdk-node`: feature extraction, local fast-path, decision call with 25 ms timeout, fail-open, async events, license cache
- [x] `packages/sdk-node`: `@fencepost/next` middleware wrapper (5-line install)
- [x] Event pipeline: ClickHouse schema, direct ingest, and the Redpanda path — decide publishes (EVENTS_SINK=kafka), `services/scorer` consumes, inserts and builds reputation
- [x] packages/bots: `ip_ranges` hydrated from live operator sources (2,018 CIDRs, v2026.10.15.2; Applebot/DuckDuckGo/CCBot sources added; Anthropic publishes none)
- [x] `sim/`: Docker simulation lab — full stack plus traffic simulator (crawler/human/impersonator/attack profiles); end-to-end verified: real events in ClickHouse, real stats in the dashboard, policy changes flip live verdicts
- [x] `apps/control`: dashboard-compat API — the dashboard's exact endpoints from ClickHouse/Postgres (stats, traffic, families, policy GET/PUT, geo/ASN/JA4), CORS, open-dashboard lab mode
- [ ] Run our own site in monitor mode; Overview shows real families (exit criterion)

## Phase 2 · Control

- [x] `apps/control`: FastAPI app — orgs, users, sites, api_keys, policies, route_rules, allowlist, bot_families, usage, audit_log (SQLAlchemy models + Alembic migration)
- [x] `apps/control`: auth — email magic link + GitHub OAuth, session management
- [x] `apps/control`: policy compiler (route rules → compiled_json served to PoPs)
- [x] `apps/control`: management API `/api/v1` with org-scoped tokens
- [x] `packages/sdk-python`: ASGI middleware with same six behaviours (extract, fast-path, decide, enforce, report, refresh-license)
- [x] `apps/dashboard`: SvelteKit app shell — left rail, site switcher, time-range picker, design tokens
- [x] `apps/dashboard`: Overview screen (stat tiles, verdicts-over-time, top families, recently seen)
- [x] `apps/dashboard`: Traffic screen (filterable table, request drawer, CSV export)
- [x] `apps/dashboard`: Bots screen (per-family rows + action dropdown)
- [x] `apps/dashboard`: Policies screen (action matrix, route rules, monitor/enforce, diff preview, allowlist)
- [x] `apps/dashboard`: route rule patterns editable inline; add-rule picker offers routes observed in traffic (requests/day) plus custom patterns
- [x] `apps/dashboard`: Install snippets syntax-highlighted (tiny escaped-input highlighter, design-token colors)
- [x] `apps/dashboard`: Install screen (framework snippets, key reveal/rotate, heartbeat status)
- [ ] Design partner blocks a crawler on one route, nothing else changes (exit criterion)

## Phase 3 · Pay

- [x] Stripe integration: products/plans, metered usage reporting, webhooks
- [x] Trial (14 days Growth), grace, suspension flow → `/v1/license` 402 → SDK no-op
- [x] Billing screen: plan, usage meter, spend cap, invoices link, trial countdown
- [ ] Stripe account in test mode with 3 products + metered price (manual — needs Stripe login)
- [ ] Test card moves a site trial → paid → suspended and the SDK follows (exit criterion)

## Phase 4 · Behaviour + launch

- [x] Behaviour layer: rate counters, header-presence heuristics, datacenter ASN seed list
- [x] Behaviour layer: honeypot paths with offender memory, HTML/asset starvation ratio, inter-request timing regularity
- [x] Alerts: new family seen, traffic spike, block-rate change → email/Slack
- [x] Alerts screen + Settings screen (members, sites, data region, retention, API tokens)
- [x] robots.txt generator mirroring active policy
- [x] Cloudflare Worker template
- [x] Low-confidence email: hourly scan of the unsure band (20–60) on enforced routes, owner email with signals and signed one-click block/allow links — console-only until FENCEPOST_RESEND_API_KEY + FENCEPOST_ALERT_FROM are set (both empty)
- [x] Blocked list view in the dashboard (g k): blocked/limited families with counts and source explanation, one-click Allow/Limit/Block/Clear via per-family policy overrides (allowlist > override > route rule > default; spoofed never inherits)
- [x] In-depth analytics: breakdowns by route × family × ASN × country × JA4, score distributions, latency percentiles, fast-path ratio
- [x] Analytics remainder: chart drill-down, server-side filtered + paginated traffic, saved views
- [x] Monitor→Enforce wizard with rule-based auto-suggested policies from observed routes (evidence lines, diff preview, keep-monitor default)
- [x] Weekly "Your week in bots" digest email (deltas, top families, first-seen, one prioritised recommendation; weekday-gated, idempotent per ISO week, console-only)
- [x] Marketing landing page at `/` plus /pricing and /crawlers (globe hero with hub-to-hub verdict signals, features, pricing, straight into the tool without login)
  - [x] Rewritten for the grown product (2026-10-16): decision-stream hero, five-layer detection stack with a client-side "what would happen to this request" demo, product tour from real lab screenshots (light + dark, `static/tour`), one-line install per SDK + CLI + MCP, beyond-blocking features, trust & compliance, audiences, honest comparison table, extended FAQ; EN + DE
- [x] Analytics overhaul: validated earthy palette, hover tooltips + legends + table views on every chart, period deltas, verified-share and HTTP/status/mode sections, per-route breakdowns, score distribution, SDK health, geo/ASN/JA4 metadata sections, URL-synced Traffic filters
- [x] Docs site (`/docs`, ten pages from the READMEs, search, drift test against the READMEs)
- [x] Status page (`/status`, real health polling, Unknown instead of fake green, no invented uptime)
- [ ] 10 design partners installed, 3 paying (exit criterion)

## Phase 5 · Depth (post-launch)

- [x] JA4 fingerprint layer (UA rotation per fingerprint, raw-tool TLS seed shapes)
- [x] HTTP/2 fingerprint as layer 4d (Akamai format, sourced seed list; forwarded proxy header or partial capture on node:http2; Go net/http cannot capture)
- [x] Shared reputation: scorer builds decayed per-prefix/JA4 aggregates from decide-authored evidence, decision API reads them as layer 5
- [x] Client challenge: HMAC-signed network-bound tokens with a sha256 proof of work, opt-in per site/route, served by both SDKs on HTML navigations only
- [x] Go SDK (`packages/sdk-go`, stdlib net/http middleware, behaviour parity with Node/Python)
- [x] Ruby (Rack: Rails/Sinatra/Hanami) and PHP (PSR-15: Laravel/Symfony/Slim) SDKs
- [x] Docs install pages for the Ruby and PHP SDKs (+ /docs/trust, DPA template, SOC2-lite security docs)
- [x] Dark mode (system/light/dark, no flash, dark chart steps validated separately)
- [x] SOC2-lite docs, DPA template (templates; not legal advice)
- [x] Slack Block/Allow buttons (webhook signed links or signature-verified Slack App)
- [ ] Jira/Linear ticket creation on alerts — deferred, picked up later (user decision 2026-10-15)
- [x] Metrics API: Prometheus-compatible `/metrics` (per-site decisions/blocks, sites, events ingested, uptime) plus the scorer's pipeline counters
- [x] MCP server (`packages/mcp`): traffic/policy tools, resources, weekly-review prompt; confirm-before-write with previews, read-only mode
- [x] AI-visibility screen (`/visibility`): AI search/agent crawlers, routes they read, index freshness, blocked-but-valuable callout
- [x] AI referral traffic on the visibility screen (SDKs report the Referer host only, sample_rate weighting, migration 002)
- [x] Weight every aggregate by sample_rate (lab: automated share 92.8% -> 76.1%, settling near 65%)
- [x] Doc review leftovers (Worker README, decide/scorer READMEs, honest region wording)
- [x] SDK mode semantics unified: the decision's (dashboard's) mode wins in every SDK, local mode is the default for mode-less decisions, `mode: "off"` is the kill switch (user decision 2026-10-15)
- [x] Content-theft radar + most-scraped ranking with an Overview panel
- [x] Policy recommendations from shared aggregates (opt-in, give-to-get, k>=5 sites / 3 orgs)
- [x] Anomaly detection with robust per-route/family/block-rate baselines (hourly, bundled email, console-only)
- [x] Benchmarks vs similar sites from consented aggregates (median, p25-p75, percentile rank)
- [x] Bot-free analytics segment: human-traffic export (CSV/JSON) + opt-in `trafficClass` flag in the SDKs for GA4/Plausible filtering
- [ ] Marketplace distribution: Vercel/Netlify integration listings, Next.js plugin
- [x] Go-to-market website (2026-10-20): positioning copy ("1-line EU-native AI bot defender", category framing, two audience pitches), prerendered bot directory `/bots/<slug>` + sitemap + OG tags, free Scraper Radar `/radar` (SSRF-fenced `GET /public/radar`), `/agencies` with a console-emailer waitlist form, `/gdpr`, `/resources` with 3 guides (en + de), ecosystem section on the landing page (apps/dashboard/README.md "Marketing site: prerendered pages")
  - [x] Website and product on two hosts (`fencepost.dev` + `app.fencepost.dev`; `PUBLIC_SITE_URL` / `PUBLIC_APP_URL`, `FENCEPOST_SITE_URL`), `pnpm dev:split` on localhost + app.localhost, sim lab split, e2e `split` project (apps/dashboard/README.md "Two hosts")
  - [x] German-language URLs (`/de/…`): every prerendered marketing and docs page (landing, pricing and docs now prerendered too) also as German HTML under `/de`, hreflang en/de/x-default, canonical per language, sitemap with both URLs + `xhtml:link` alternates, language switch = links between the two URLs, a different stored/browser language only gets a dismissible suggestion (apps/dashboard/README.md "Language URLs")
  - [ ] Publish the packages (npm `@fencepost/node`, PyPI `fencepost`, RubyGems, Packagist, Go module path) — the install lines on the site assume they exist
  - [x] OG image cards (1200×630 PNG, per page and language) for the directory, guides, landing, pricing and index pages, rendered at build time (satori + resvg-wasm) through a prerendered endpoint; `og:image`, `twitter:image`, `summary_large_image` (apps/dashboard/README.md "OG image cards")
- [x] Free log-analyzer CLI (`packages/cli`, `uvx fencepost-cli access.log`): nginx/Vercel/Caddy/gz, offline, impersonator banner
- [x] Public shareable bot report (`/r/<token>`, opt-in, anonymized, revocable)
- [x] Link previews for `/r/*` (server-rendered OG tags + PNG card)

## Phase 6 · Model + monetise

- [x] ML pipeline in shadow mode: feature logging (migration 006), `services/trainer` (GBDT, weak labels), validated tree-ensemble loader in decide, shadow score never changes a verdict (ADR 0003)
- [ ] Let a model influence verdicts — only after the ADR 0003 gates (real labelled traffic, non-rule label source, weeks of shadow review, per-site flag)
- [ ] Feature logging must follow the site's data region (today: default region only; off by default)
- [ ] Simulator humans should fetch assets (otherwise every lab human trips `bh_no_assets` and training has no negatives)
- [x] Pay-per-crawl beta: charge action, 402 + crawler-price (Cloudflare convention), ledger, /monetize
- [x] Pay-per-crawl settlement stage 0, receipts and export (no money moves): decide sends `crawler-receipt: fpr_…` on every billable charge (Web Bot Auth signed + verified + charged) and ledgers `receipt_id` / `signed` / `currency` (ClickHouse 007); monthly statement per crawler operator on /monetize (line items, informational 15 % commission, unsigned / unverified / 402 / monitor reported separately, receipts) with a streamed CSV of every receipt and a server-side PDF (fpdf2) carrying a SHA-256 digest of the CSV's receipt column; admin revenue lists billable amount + commission per month (apps/control/README.md "Pay-per-crawl statements")
- [ ] Pay-per-crawl settlement stage 1: operator accounts + invoicing through Stripe Billing (the operator signs up, its statements become Stripe invoices, monthly snapshot of closed statements in Postgres) — trigger: first paying operator
- [ ] Pay-per-crawl settlement stage 2: payouts to sites through Stripe Connect, the 15 % commission actually taken — trigger: first paying operator
- [ ] WBA-signed payment headers: require `crawler-max-price` / `crawler-exact-price` to be a covered component of the Web Bot Auth signature before a charge is billable (today a valid signature over the standard components is enough)
- [x] SDKs forward crawler-max-price and apply decide's response headers/body (strict crawler-* allowlist)
- [x] `charged` mapped into events (migration 005)
- [x] Web Bot Auth verification (RFC 9421, Ed25519, background key directories) incl. SDK header/authority forwarding
- [x] Managed llms.txt mirroring the policy
- [x] OpenAI's WBA key-directory origin verified live (https://chatgpt.com, one Ed25519 key)
- [x] Enforced data regions: per-site `eu`/`us`, region in the license, writes/reads/reputation per region, region locked once a key is used or data stored
- [x] Agency portfolio view (`/portfolio`) + working site switcher across all screens
- [x] White-label client reports for agencies (branding, printable org-scoped report)
- [ ] US PoP (opt-in)
