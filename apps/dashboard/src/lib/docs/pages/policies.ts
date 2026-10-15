import type { DocPage } from '../types';

// Verbatim from services/decide/README.md (Client challenge); checked in docs.test.ts.
export const CHALLENGE_JSON = `"challenge": { "enabled": true, "difficulty": 16, "routes": ["/blog/*"] }`;

export const POLICY_EXAMPLE = `{
  "default_mode": "monitor",
  "default_actions": {
    "search_engine": "allow",
    "ai_training": "block",
    "ai_search": "limit",
    "ai_agent": "allow",
    "unverified_automation": "limit",
    "unknown": "allow"
  },
  "routes": [
    { "pattern": "/blog/*", "mode": "enforce", "actions": { "ai_training": "block" } }
  ],
  "family_actions": { "perplexity:perplexitybot": "allow" },
  "allowlist": [{ "kind": "ip", "value": "198.51.100.0/24" }]
}`;

export const policies: DocPage = {
	slug: 'policies',
	title: 'Policies',
	group: 'Concepts',
	lead: 'A site policy maps each policy group to an action, per route, in monitor or enforce mode. Edit it in the dashboard; the decision API picks up a compiled version within 60 seconds.',
	sources: [
		'services/decide/README.md',
		'services/decide/internal/policy/policy.go',
		'apps/control/README.md'
	],
	sections: [
		{
			heading: 'Groups',
			blocks: [
				{
					type: 'p',
					text: 'Every decision lands in exactly one policy group, derived from the family’s purpose and the score:'
				},
				{
					type: 'table',
					head: ['group', 'who'],
					rows: [
						[
							'`ai_training`',
							'AI crawlers with purpose `training` (bulk collection for model training)'
						],
						['`ai_search`', 'AI crawlers with purpose `search` (AI search / answer indexing)'],
						['`ai_agent`', 'AI crawlers with purpose `agent` (live, user-triggered fetches)'],
						['`search_engine`', 'verified classic search engines'],
						['`unverified_automation`', 'raw tools, spoofed bots and high-score unknowns'],
						['`unknown`', 'everything else']
					]
				}
			]
		},
		{
			heading: 'Actions',
			blocks: [
				{
					type: 'table',
					head: ['action', 'what the SDK does when enforcing'],
					rows: [
						['`allow`', 'pass through'],
						['`limit`', '429 + `Retry-After`'],
						[
							'`cache`',
							'pass with `X-Fencepost-Cache-Hint` (serving snapshots is the platform’s job)'
						],
						['`tarpit`', 'delay (capped at 5 s), then pass'],
						[
							'`block`',
							'403 (or the policy-provided status) with a short body including the request id'
						]
					]
				},
				{
					type: 'p',
					text: 'Built-in defaults when a policy omits a group: `search_engine` allow, `ai_training` block, `ai_search` limit, `ai_agent` allow, `unverified_automation` limit, `unknown` allow.'
				}
			]
		},
		{
			heading: 'Route rules',
			blocks: [
				{
					type: 'p',
					text: 'Route rules override the site defaults for matching paths. Patterns match exactly, or with a trailing `/*` wildcard that matches the prefix and anything below it. The **first matching route wins**. Rules match the path without its query string, so `/pricing?ref=x` still matches a `/pricing` rule.'
				},
				{ type: 'code', lang: 'json', code: POLICY_EXAMPLE, title: 'policy (excerpt)' },
				{
					type: 'p',
					text: 'Without a policy from the control plane, the decision API uses an embedded default: monitor mode everywhere, `/blog/*` enforced against AI-training crawlers.'
				}
			]
		},
		{
			heading: 'Precedence',
			blocks: [
				{
					type: 'p',
					text: 'For each request the first of these that applies decides the action:'
				},
				{
					type: 'list',
					ordered: true,
					items: [
						'**Allowlist** — entries by `ua` or `ip` (a single address or CIDR). Always allows.',
						'**Family override** (`family_actions`) — a site-wide action for one family id, e.g. `openai:gptbot`. `spoofed:*` families never match an override, so allowing a bot never lets its impersonators through.',
						'**Route rule** — the first route whose pattern matches, for the request’s group.',
						'**Site default** — `default_actions` for the group.'
					]
				},
				{
					type: 'p',
					text: 'Family overrides can be set from the dashboard’s Blocked view, the management API (`POST /api/v1/blocked/action`) or the [MCP server](/docs/mcp). Each change compiles a new policy version and writes an audit-log entry.'
				}
			]
		},
		{
			heading: 'Monitor vs enforce',
			blocks: [
				{
					type: 'p',
					text: 'Mode is set by `default_mode` and can be overridden per route (`mode` on a route rule; empty inherits the default). In `monitor` the decision API forces the status to 200 and the SDK records the verdict but passes the request through. In `enforce` the SDK acts on it.'
				},
				{
					type: 'p',
					text: 'A route rule’s mode (or `default_mode` when the rule leaves it empty) is what the SDK follows: every decision carries it, and it wins over the SDK’s own `mode` option. That option is only the default for decisions made without the API — fast-path verdicts and fail-open decisions — so flipping a route to enforce here takes effect with no redeploy: within about two minutes (the policy compiles within 60 seconds, and verdicts the SDK cached under the old mode expire within 60 more).'
				},
				{
					type: 'note',
					text: 'The one local override is `mode: "off"`: the SDK then does nothing at all (no API calls, no events), whatever the policy says. It is the emergency switch — set `FENCEPOST_MODE=off` and redeploy or restart to take Fencepost out of the path entirely.'
				}
			]
		},
		{
			heading: 'Client challenge',
			blocks: [
				{ type: 'p', text: 'A site policy may carry:' },
				{ type: 'code', lang: 'json', code: CHALLENGE_JSON },
				{
					type: 'list',
					items: [
						'Absent — the default — means no visitor is ever challenged. Empty `routes` means every route.',
						'Only requests on a matching route that score in the unsure band (20–60) are challenged.',
						'`difficulty` is the number of leading zero bits; 16 is a few milliseconds of browser CPU.',
						'Only HTML navigations are challenged — never an API call or an asset — at most once per navigation, and never in monitor mode.'
					]
				}
			]
		},
		{
			heading: 'robots.txt',
			blocks: [
				{
					type: 'p',
					text: '`GET /api/v1/sites/{id}/robots.txt` returns `Disallow` lines for the families the active policy blocks, so polite crawlers get a consistent answer.'
				}
			]
		}
	]
};
