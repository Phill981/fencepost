import type { DocPage } from '../types';

export const MGMT_CURL = `export FENCEPOST_TOKEN=fp_mgmt_…   # shown once when you create it

curl -s -H "Authorization: Bearer $FENCEPOST_TOKEN" \\
  https://<control-plane>/api/v1/bot-families`;

export const BLOCKED_ACTION = `curl -s -X POST \\
  -H "Authorization: Bearer $FENCEPOST_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{"family": "perplexity:perplexitybot", "action": "allow"}' \\
  https://<control-plane>/api/v1/blocked/action`;

export const METRICS_CURL = `curl -s https://<control-plane>/metrics | grep -v '^#'`;

export const managementApi: DocPage = {
	slug: 'management-api',
	title: 'Management API',
	group: 'Reference',
	lead: 'Everything the dashboard does goes through the control plane’s `/api/v1` API — sites, keys, policies, allowlists, usage and events — scriptable with an org-scoped management token.',
	sources: ['apps/control/README.md', 'packages/mcp/README.md'],
	sections: [
		{
			heading: 'Authentication',
			blocks: [
				{
					type: 'p',
					text: 'Requests to `/api/v1/*` authenticate with a dashboard session cookie **or** `Authorization: Bearer <mgmt token>`, and are scoped to the token’s org. Management tokens act with admin rights inside their org.'
				},
				{
					type: 'p',
					text: 'Create a token in the dashboard (Settings → API tokens) or with `POST /api/v1/orgs/{org_id}/tokens`. The secret is shown only once.'
				},
				{ type: 'code', lang: 'sh', code: MGMT_CURL },
				{
					type: 'p',
					text: 'Interactive OpenAPI docs are served by the control plane at `/docs`.'
				}
			]
		},
		{
			heading: 'Organisations and sites',
			id: 'orgs-and-sites',
			blocks: [
				{
					type: 'table',
					head: ['endpoint', 'purpose'],
					rows: [
						[
							'`/api/v1/orgs`',
							'org CRUD; members (invite by email); mgmt tokens; audit log (`/orgs/{id}/audit`)'
						],
						[
							'`/api/v1/orgs/{id}/sites`, `/api/v1/sites/{id}`',
							'sites CRUD (plan site limits enforced; `default_mode: enforce` needs Starter or up)'
						],
						[
							'`/api/v1/sites/{id}/keys`',
							'create (`fp_live_…`/`fp_test_…`, secret shown **once**, sha256 at rest), rotate (the old key gets a 24 h overlap window), masked list'
						],
						['`/api/v1/bot-families`', 'read-only bot-family catalog'],
						[
							'`/api/v1/sites/{id}/report-share`',
							'the opt-in [public bot report](/docs/privacy#public-report): `GET` the active share, `POST` `{range, showName}` to create one (token shown **once**, revokes any previous), `PATCH` its settings, `DELETE` to revoke. The report itself is `GET /public/report/{token}`, unauthenticated.'
						]
					]
				}
			]
		},
		{
			heading: 'Policies and allowlists',
			id: 'policies',
			blocks: [
				{
					type: 'table',
					head: ['endpoint', 'purpose'],
					rows: [
						['`GET /api/v1/sites/{id}/policy`', 'current policy'],
						['`PUT /api/v1/sites/{id}/policy/draft`', 'save a draft'],
						[
							'`POST /api/v1/sites/{id}/policy/compile`',
							'validate, bump the version, write route rules and an audit-log entry. The compiled JSON is exactly what the decision API consumes.'
						],
						[
							'`/api/v1/sites/{id}/robots.txt`',
							'`Disallow` lines for families the active policy blocks'
						],
						['`/api/v1/sites/{id}/allowlist`', 'allowlist CRUD'],
						[
							'`GET /api/v1/blocked?range=`',
							'families the policy blocks or limits, and why (family override, route rule or site default), plus the allowlist'
						],
						[
							'`POST /api/v1/blocked/action`',
							'`{family, action: allow|block|limit|clear}` sets or clears a per-family override (new version + audit log)'
						]
					]
				},
				{ type: 'code', lang: 'sh', code: BLOCKED_ACTION },
				{
					type: 'p',
					text: 'The decision API applies a new policy version on its next 60 s refresh. Precedence is described in [Policies](/docs/policies#precedence).'
				}
			]
		},
		{
			heading: 'Usage, events and alerts',
			id: 'usage',
			blocks: [
				{
					type: 'table',
					head: ['endpoint', 'purpose'],
					rows: [
						['`/api/v1/sites/{id}/usage`', 'hourly decision counters'],
						[
							'`/api/v1/sites/{id}/events`',
							'request events (deterministic demo data with `"demo": true` when ClickHouse is not configured)'
						],
						[
							'`/api/v1/sites/{id}/alert-rules`, `…/alert-events`',
							'alert rules CRUD and fired events'
						],
						[
							'`/api/v1/orgs/{id}/billing`',
							'summary (plan, included requests, feature matrix, month-to-date overage), `POST …/checkout`, `POST …/portal`, `GET …/invoices`, `PUT …/spend-cap` (checkout, portal and spend cap need the owner role); the plan catalogue and feature matrix at `GET /api/v1/billing/plans`'
						]
					]
				},
				{
					type: 'p',
					text: 'Plans: **Free** (0 €, 1 site, 50,000 requests/month, monitor mode only), **Starter** (29 €, 3 sites, 500,000, enforcement, analytics exports, alerts), **Growth** (149 €, 10 sites, 5M, pay-per-crawl beta, benchmarks and recommendations), **Agency** (from 399 €, unlimited sites, from 15M, portfolio and white-label reports). A request is one classified request (one decision). Overage on paid plans is 12 € per additional 1M requests, pro-rated, fail-open: never a cutoff. Pay-per-crawl keeps a 15 % commission on settled tolls (settlement is not live).'
				},
				{
					type: 'p',
					text: 'A call that needs a higher plan answers **402** with `{"detail": {"error": "plan_required", "feature", "plan", "required_plan", "message", "upgrade_url"}}`, for example publishing an `enforce` policy on Free or `GET /api/v1/portfolio` below Agency. `upgrade_url` is the Billing screen opening that plan’s checkout.'
				}
			]
		},
		{
			heading: 'Dashboard stats',
			id: 'stats',
			blocks: [
				{
					type: 'p',
					text: 'The dashboard reads flat endpoints under `/api/v1` (all `GET` unless noted, `range` ∈ `1h|24h|7d|30d`). With several sites, pass `?site=<id>`; without it the control plane picks a default site.'
				},
				{
					type: 'list',
					items: [
						'`/sites` — visible sites',
						'`/portfolio` — every site of the caller’s org(s) in one payload, with deltas against the previous window (no `?site=`)',
						'`/stats/overview`, `/stats/verdicts`, `/stats/classification` — headline numbers and per-class series',
						'`/stats/http`, `/stats/routes`, `/stats/scores` — method/status/mode mix, per-route class mix, score distribution',
						'`/stats/geo`, `/stats/asns`, `/stats/ja4` — metadata breakdowns',
						'`/stats/most-scraped` — the routes automated traffic fetches most',
						'`/visibility` — AI crawler families, what AI reads, blocked-but-valuable crawlers and visits referred by AI assistants',
						'`/families`, `/families/recent`, `/traffic`, `/routes/observed`',
						'`/policy` (GET and PUT) — the compiled policy; PUT validates, compiles and versions it'
					]
				}
			]
		},
		{
			heading: 'Metrics',
			blocks: [
				{
					type: 'p',
					text: '`GET /metrics` on the control plane serves Prometheus exposition text. Results are cached for 30 s.'
				},
				{
					type: 'table',
					head: ['metric', 'meaning'],
					rows: [
						['`fencepost_decisions_total{site,name}`', 'decisions per site, from hourly usage'],
						['`fencepost_blocked_total{site,name}`', 'blocked requests per site'],
						['`fencepost_sites_total`', 'sites configured'],
						[
							'`fencepost_events_ingested_total`',
							'events stored in the last hour — omitted when ClickHouse is absent rather than reported as zero'
						],
						['`fencepost_control_uptime_seconds`', 'control-plane process uptime']
					]
				},
				{ type: 'code', lang: 'sh', code: METRICS_CURL },
				{
					type: 'p',
					text: 'Set `FENCEPOST_METRICS_TOKEN` to require `Authorization: Bearer <token>` on `/metrics`; unset, it is unauthenticated (fine inside a private network). `FENCEPOST_METRICS_ENABLED=0` turns it off.'
				}
			]
		},
		{
			heading: 'Health',
			blocks: [
				{
					type: 'p',
					text: 'Both services expose an unauthenticated liveness check: `GET /healthz` on the control plane and on the decision API. The [status page](/status) polls them when configured.'
				}
			]
		}
	]
};
