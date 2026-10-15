# Fencepost — Build TODO

Tick items as they land. Phases follow §10 of the build plan.

## Phase 0 · Foundations

- [x] Monorepo scaffold: folder per component, pnpm workspace, uv projects, Go module
- [x] Private GitHub repo created and pushed
- [x] Local dev infra: docker-compose with Postgres 16, Redis 7, ClickHouse, Redpanda
- [x] CI: GitHub Actions (lint + test per component)
- [x] Design tokens as a single CSS file (off-white / charcoal / sage accent)
- [ ] Hetzner + Fly.io accounts and app skeletons (manual — requires account signup)
- [ ] Domain registration + trademark search (manual)
- [ ] npm org `@fencepost`, PyPI names reserved (manual)
- [x] OpenTelemetry wiring (control plane + scorer spans, opt-in via endpoint env; Jaeger in the sim lab). Decide-side instrumentation still open; Grafana Cloud export when hosting exists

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
- [ ] In-depth analytics: drill-down from every chart to the underlying requests, breakdowns by route × family × ASN × country, score distributions, latency percentiles, fast-path ratio, saved filters — the customer must be able to see exactly what is happening and why
- [x] Monitor→Enforce wizard with rule-based auto-suggested policies from observed routes (evidence lines, diff preview, keep-monitor default)
- [x] Weekly "Your week in bots" digest email (deltas, top families, first-seen, one prioritised recommendation; weekday-gated, idempotent per ISO week, console-only)
- [x] Marketing landing page at `/` plus /pricing and /crawlers (globe hero with hub-to-hub verdict signals, features, pricing, straight into the tool without login)
- [x] Analytics overhaul: validated earthy palette, hover tooltips + legends + table views on every chart, period deltas, verified-share and HTTP/status/mode sections, per-route breakdowns, score distribution, SDK health, geo/ASN/JA4 metadata sections, URL-synced Traffic filters
- [x] Docs site (`/docs`, ten pages from the READMEs, search, drift test against the READMEs)
- [x] Status page (`/status`, real health polling, Unknown instead of fake green, no invented uptime)
- [ ] 10 design partners installed, 3 paying (exit criterion)

## Phase 5 · Depth (post-launch)

- [x] JA4 fingerprint layer (UA rotation per fingerprint, raw-tool TLS seed shapes); HTTP-2 SETTINGS fingerprinting still open
- [x] Shared reputation: scorer builds decayed per-prefix/ASN/JA4 aggregates, decision API reads them as layer 5
- [x] Client challenge: HMAC-signed network-bound tokens with a sha256 proof of work, opt-in per site/route, served by both SDKs on HTML navigations only
- [x] Go SDK (`packages/sdk-go`, stdlib net/http middleware, behaviour parity with Node/Python)
- [ ] Rails / PHP SDKs
- [x] Dark mode (system/light/dark, no flash, dark chart steps validated separately)
- [ ] SOC2-lite docs, DPA template
- [x] Slack Block/Allow buttons (webhook signed links or signature-verified Slack App)
- [ ] Jira/Linear ticket creation on alerts — deferred, picked up later (user decision 2026-10-15)
- [x] Metrics API: Prometheus-compatible `/metrics` (per-site decisions/blocks, sites, events ingested, uptime) plus the scorer's pipeline counters
- [x] MCP server (`packages/mcp`): traffic/policy tools, resources, weekly-review prompt; confirm-before-write with previews, read-only mode
- [x] AI-visibility screen (`/visibility`): AI search/agent crawlers, routes they read, index freshness, blocked-but-valuable callout
- [x] AI referral traffic on the visibility screen (SDKs report the Referer host only, sample_rate weighting, migration 002)
- [x] Weight every aggregate by sample_rate (lab: automated share 92.8% -> 76.1%, settling near 65%)
- [ ] Doc review leftovers: Worker template README behaviour table; services/decide and services/scorer READMEs for the event normalisation; the privacy page's region claims (EU/Hetzner, opt-in US PoP) come from the plan and are not enforced in code yet
- [x] SDK mode semantics unified: the decision's (dashboard's) mode wins in every SDK, local mode is the default for mode-less decisions, `mode: "off"` is the kill switch (user decision 2026-10-15)
- [x] Content-theft radar + most-scraped ranking with an Overview panel
- [x] Policy recommendations from shared aggregates (opt-in, give-to-get, k>=5 sites / 3 orgs)
- [x] Anomaly detection with robust per-route/family/block-rate baselines (hourly, bundled email, console-only)
- [x] Benchmarks vs similar sites from consented aggregates (median, p25-p75, percentile rank)
- [ ] Bot-free analytics segment: GA4/Plausible export or integration
- [ ] Marketplace distribution: Vercel/Netlify integration listings, Next.js plugin
- [x] Free log-analyzer CLI (`packages/cli`, `uvx fencepost-cli access.log`): nginx/Vercel/Caddy/gz, offline, impersonator banner
- [x] Public shareable bot report (`/r/<token>`, opt-in, anonymized, revocable)
- [ ] Server-render or prerender `/r/*` so link previews see the report's OpenGraph tags

## Phase 6 · Model + monetise

- [ ] GBDT scorer trained on logged feature vectors (replaces hand-tuned weights)
- [x] Pay-per-crawl beta: charge action, 402 + crawler-price (Cloudflare convention), ledger, /monetize
- [ ] Pay-per-crawl settlement (real payments, per-crawler accounts/budgets, invoicing) and WBA-signed payment headers
- [x] SDKs forward crawler-max-price and apply decide's response headers/body (strict crawler-* allowlist)
- [ ] Map the SDKs' `charged` event field in decide's events normalisation (crawl_ledger is the source of truth today)
- [x] Web Bot Auth verification (RFC 9421, Ed25519, background key directories) incl. SDK header/authority forwarding
- [x] Managed llms.txt mirroring the policy
- [x] OpenAI's WBA key-directory origin verified live (https://chatgpt.com, one Ed25519 key)
- [x] Agency portfolio view (`/portfolio`) + working site switcher across all screens
- [ ] White-label reports for agencies
- [ ] US PoP (opt-in)
