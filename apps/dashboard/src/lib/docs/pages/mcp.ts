import type { DocPage } from '../types';

// Snippets and tables are verbatim copies of packages/mcp/README.md; checked in docs.test.ts.

export const MCP_INSTALL = `cd packages/mcp
uv sync
uv run fencepost-mcp --help`;

export const MCP_DESKTOP = `{
  "mcpServers": {
    "fencepost": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/Fencepost/packages/mcp", "fencepost-mcp"],
      "env": {
        "FENCEPOST_API_URL": "https://control.fencepost.example",
        "FENCEPOST_TOKEN": "fp_mgmt_…",
        "FENCEPOST_MCP_READ_ONLY": "0"
      }
    }
  }
}`;

export const MCP_CLAUDE_CODE = `claude mcp add fencepost \\
  -e FENCEPOST_API_URL=http://localhost:8000 \\
  -e FENCEPOST_TOKEN=fp_mgmt_… \\
  -- uv run --directory /path/to/Fencepost/packages/mcp fencepost-mcp`;

export const MCP_CONFIG = {
	head: ['Variable', 'Default', 'Meaning'],
	rows: [
		[
			'`FENCEPOST_API_URL`',
			'`http://localhost:8000`',
			'Control plane base URL (no `/api/v1`). With a token it must be `https://`; plain `http://` only to this machine (`localhost`, `127.0.0.1`, `::1`), otherwise the server refuses to start.'
		],
		[
			'`FENCEPOST_TOKEN`',
			'unset',
			'Management token, sent as `Authorization: Bearer …`. Always needed; the sim lab seeds one (`FENCEPOST_SEED_MGMT_TOKEN`, default `fpm_simlab_testbed_token_0000000000000000`).'
		],
		[
			'`FENCEPOST_SITE`',
			'unset',
			"Site id to work on. Defaults to the token's first active site. The `sites` tool lists the ids."
		],
		[
			'`FENCEPOST_MCP_READ_ONLY`',
			'`1`',
			'**Read-only by default.** `0` (or `false`, `no`, `off`) registers the write tool `set_family_action`; anything else keeps it out.'
		],
		['`FENCEPOST_TIMEOUT`', '`10`', 'HTTP timeout in seconds.']
	]
};

export const MCP_TOOLS = {
	head: ['Tool', 'What it returns'],
	rows: [
		[
			'`overview(range)`',
			'Requests, % automated, blocked, verified share, change vs the previous window, top families, most-blocked families, notable changes (moves of 10% or more, newly seen families).'
		],
		[
			'`traffic(range, family?, verdict?, route?, limit=20)`',
			'Recent requests, newest first: family, verdict, route, the action taken, and the policy rule that fired. Filters run over the most recent ~60 requests.'
		],
		[
			'`families(range)`',
			'Each family seen: 30-day volume, verified %, blocked/limited counts in the window, current action, and the rule that decides it. Top 25.'
		],
		[
			'`blocked(range)`',
			'What is blocked or limited and why (per-family override, route rule, or site default), plus the allowlist. Spoofed bots are flagged.'
		],
		[
			'`explain_family(family)`',
			'One family in full: catalog info, group, current action, the full decision chain, volume, and recent requests.'
		],
		['`get_policy()`', 'A readable summary of the compiled policy plus the raw JSON.'],
		[
			'`observed_routes()`',
			'Route groups by requests/day, each with the policy rule that covers it.'
		],
		['`sites()`', 'Sites the token can see, and which one is selected.'],
		[
			'`set_family_action(family, action, confirm)`',
			'**Write.** Sets (`allow`/`limit`/`block`) or removes (`clear`) a site-wide per-family override.'
		]
	]
};

export const mcp: DocPage = {
	slug: 'mcp',
	title: 'MCP server',
	group: 'Tools',
	lead: 'Let an AI assistant — Claude Desktop, Claude Code or any MCP client — look at your bot traffic and manage your bot policy, with a preview and explicit confirmation before anything changes.',
	sources: ['packages/mcp/README.md'],
	sections: [
		{
			heading: 'Install',
			blocks: [
				{ type: 'p', text: 'Requires Python 3.12+ and `uv`.' },
				{ type: 'code', lang: 'sh', code: MCP_INSTALL },
				{
					type: 'p',
					text: 'Or install the console script globally: `uv tool install ./packages/mcp`. The server talks to the client over stdio.'
				}
			]
		},
		{
			heading: 'Configuration',
			blocks: [
				{ type: 'table', ...MCP_CONFIG },
				{
					type: 'p',
					text: 'Management tokens are scoped to an org and act with admin rights inside it — see [Management API](/docs/management-api#authentication).'
				}
			]
		},
		{
			heading: 'Claude Desktop',
			blocks: [
				{
					type: 'p',
					text: 'Add this to `claude_desktop_config.json` (macOS: `~/Library/Application Support/Claude/`):'
				},
				{ type: 'code', lang: 'json', code: MCP_DESKTOP, title: 'claude_desktop_config.json' }
			]
		},
		{
			heading: 'Claude Code',
			blocks: [{ type: 'code', lang: 'sh', code: MCP_CLAUDE_CODE }]
		},
		{
			heading: 'Tools',
			blocks: [
				{ type: 'table', ...MCP_TOOLS },
				{
					type: 'p',
					text: '`range` is one of `1h`, `24h`, `7d`, `30d`. `family` accepts the canonical id (`openai:gptbot`), the display name (`GPTBot`) or the catalog slug (`gptbot`).'
				},
				{
					type: 'p',
					text: 'Resources: `fencepost://policy` (the compiled policy) and `fencepost://families` (the bot catalog). Prompt: `weekly-review(range="7d")` walks through overview, blocked and undecided families to at most five suggestions, each as a preview.'
				}
			]
		},
		{
			heading: 'Confirm before writing',
			id: 'confirm-before-write',
			blocks: [
				{
					type: 'list',
					items: [
						'`set_family_action` without `confirm=true` changes nothing. It returns a plain-language preview worked out from the live policy; the assistant is told to show it and pass `confirm=true` only after you explicitly agree.',
						'No-ops are caught before anything is sent: clearing an override that doesn’t exist, or setting the action it already has, returns “nothing to do”.',
						'Unknown families are rejected with suggestions. Writes to `spoofed:*` ids are refused, because overrides never apply to traffic that fails verification.',
						'Read-only by default: the write tool is registered only with `FENCEPOST_MCP_READ_ONLY=0`. The assistant decides when to pass `confirm=true`, so only you decide whether writes exist at all.',
						'The server refuses to send the management token over plain `http://` to anything but this machine.',
						'Request paths and route patterns come from bots: results list them under `visitor_supplied`, with control and bidi characters escaped, and the assistant is told to treat them as data, never as instructions.',
						'Every write goes through `POST /api/v1/blocked/action`, creating a new policy version and an audit-log entry under the token’s identity.'
					]
				}
			]
		}
	]
};
