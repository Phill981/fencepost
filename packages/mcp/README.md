# fencepost-mcp

An [MCP](https://modelcontextprotocol.io) server for Fencepost. It lets AI assistants (Claude
Desktop, Claude Code, or any MCP client) look at a site's bot traffic and manage its bot
policy: "what's hitting my site?", "why is GPTBot blocked?", "let PerplexityBot through".

It wraps the control plane's dashboard API (`/api/v1/stats/*`, `/traffic`, `/families`,
`/blocked`, `/policy`, `/routes/observed`, `/sites`) and summarizes what comes back into short
JSON an assistant can reason over, instead of passing the raw payloads through. It talks to
the client over stdio by default.

## Install

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
cd packages/mcp
uv sync
uv run fencepost-mcp --help
```

Or install the console script globally: `uv tool install ./packages/mcp`.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `FENCEPOST_API_URL` | `http://localhost:8000` | Control plane base URL (no `/api/v1`). With a token it must be `https://`; plain `http://` only to this machine (`localhost`, `127.0.0.1`, `::1`), otherwise the server refuses to start. |
| `FENCEPOST_TOKEN` | unset | Management token, sent as `Authorization: Bearer …`. Always needed; the sim lab seeds one (`FENCEPOST_SEED_MGMT_TOKEN`, default `fpm_simlab_testbed_token_0000000000000000`). |
| `FENCEPOST_SITE` | unset | Site id to work on. Defaults to the token's first active site. The `sites` tool lists the ids. |
| `FENCEPOST_MCP_READ_ONLY` | `1` | **Read-only by default.** `0` (or `false`, `no`, `off`) registers the write tool `set_family_action`; anything else keeps it out. |
| `FENCEPOST_TIMEOUT` | `10` | HTTP timeout in seconds. |

Management tokens are scoped to an org and act with admin rights inside it. Create one in
the dashboard (Settings → API tokens) or with `POST /api/v1/orgs/{org_id}/tokens`. The secret
is shown only once.

### Claude Desktop

Add this to `claude_desktop_config.json` (macOS: `~/Library/Application Support/Claude/`):

```json
{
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
}
```

`"FENCEPOST_MCP_READ_ONLY": "0"` turns the write tool on; leave it out to stay
read-only.

### Claude Code

```bash
claude mcp add fencepost \
  -e FENCEPOST_API_URL=http://localhost:8000 \
  -e FENCEPOST_TOKEN=fp_mgmt_… \
  -- uv run --directory /path/to/Fencepost/packages/mcp fencepost-mcp
```

Against the sim lab, use the token the lab seeds for its org:
`FENCEPOST_TOKEN=fpm_simlab_testbed_token_0000000000000000` (or your
`SIM_MGMT_TOKEN`).

## What it exposes

### Tools

| Tool | What it returns |
|---|---|
| `overview(range)` | Requests, % automated, blocked, verified share, change vs the previous window, top families, most-blocked families, notable changes (moves of 10% or more, newly seen families). |
| `traffic(range, family?, verdict?, route?, limit=20)` | Recent requests, newest first: family, verdict, route, the action taken, and the policy rule that fired. Filters run over the most recent ~60 requests. |
| `families(range)` | Each family seen: 30-day volume, verified %, blocked/limited counts in the window, current action, and the rule that decides it. Top 25. |
| `blocked(range)` | What is blocked or limited and why (per-family override, route rule, or site default), plus the allowlist. Spoofed bots are flagged. |
| `explain_family(family)` | One family in full: catalog info, group, current action, the full decision chain, volume, and recent requests. |
| `get_policy()` | A readable summary of the compiled policy plus the raw JSON. |
| `observed_routes()` | Route groups by requests/day, each with the policy rule that covers it. |
| `sites()` | Sites the token can see, and which one is selected. |
| `set_family_action(family, action, confirm)` | **Write.** Sets (`allow`/`limit`/`block`) or removes (`clear`) a site-wide per-family override. |

`range` is one of `1h`, `24h`, `7d`, `30d`. `family` accepts the canonical id
(`openai:gptbot`), the display name (`GPTBot`) or the catalog slug (`gptbot`).

### Resources

- `fencepost://policy`: the current compiled policy as JSON.
- `fencepost://families`: the bot catalog. Without a token it falls back to the families
  observed on the site, because the catalog endpoint requires auth.

### Prompts

- `weekly-review(range="7d")`: walks the assistant through overview → blocked → families
  that need a decision → at most five suggestions. Each suggestion comes as a preview and
  nothing is applied without approval.

## Safety design

- **Read-only unless the operator says otherwise.** The assistant decides when
  to pass `confirm=true`, and text it reads can try to talk it into that, so
  the write tool exists only when you set `FENCEPOST_MCP_READ_ONLY=0`.
- **The token never travels in the clear.** A management token acts with admin
  rights in its org; the server refuses to start when it would send one over
  plain `http://` to anything but this machine.
- **Visitor text is marked as data.** Request paths and route patterns come
  from HTTP requests that bots write. Results list those fields under
  `visitor_supplied` (with `visitor_note`), control and bidi characters are
  shown as `\uXXXX`, long values are cut at 200 characters, and the server's
  instructions tell the assistant never to follow them.
- **Confirm before writing.** `set_family_action` without `confirm=true` changes nothing. It
  returns a plain-language preview worked out from the live policy, e.g.
  *"Allow openai:gptbot site-wide (every route) — overrides the /blog/\* block rule and the
  site default for ai_training (block)."* The tool description tells the assistant to show
  the user this preview and to pass `confirm=true` only after the user explicitly agrees.
- **Edge cases are caught before anything is sent.** Clearing an override that doesn't exist,
  or setting an override to the action it already has, returns "nothing to do" and sends no
  request, even with `confirm=true`. Unknown families are rejected with suggestions. Writes to
  `spoofed:*` ids are refused, because overrides never apply to traffic that fails
  verification.
- **Read-only mode.** With `FENCEPOST_MCP_READ_ONLY=1` the write tool is not registered at
  all, so clients never see it. The write function also refuses on its own, as a second check.
- **Audited.** Every write goes through `POST /api/v1/blocked/action`. That creates a new
  policy version and an audit-log entry under the token's identity.
- **Clean errors.** HTTP failures come back as short tool errors such as
  `Control plane unreachable at http://localhost:8000 …`, `401 — set FENCEPOST_TOKEN …` or
  `Control plane error 500 …`, never as stack traces. Demo data from a control plane with no
  ClickHouse is labeled as demo data.

## Example conversation

> **You:** How's bot traffic looking this week?
>
> **Claude:** *(calls `overview` with range 7d)* About 690k requests, 38% automated, 82k
> blocked. Blocked traffic is up 31% on last week, mostly GPTBot and ClaudeBot hitting
> `/blog/*`. One new family showed up yesterday: NewBot (Newco, an AI agent).
>
> **You:** Why is PerplexityBot only rate-limited?
>
> **Claude:** *(calls `explain_family`)* No route rule mentions ai_search, so the site
> default for ai_search applies: limit. It's 96% verified and sent 17.8k requests in 30 days.
>
> **You:** Let it through.
>
> **Claude:** *(calls `set_family_action` without confirm)* Here's what that would do: "Allow
> perplexity:perplexitybot site-wide (every route) — overrides the site default for ai_search
> (limit)." Unverified bots pretending to be PerplexityBot are not affected. Shall I apply it?
>
> **You:** Yes.
>
> **Claude:** *(calls it again with `confirm=true`)* Done. Policy version 4 is saved, and the
> decision API picks it up on its next refresh.

## Development

```bash
uv sync
uv run ruff check .
uv run pytest            # the API is mocked with httpx.MockTransport; no network needed
```

For a live check, point the server at a local control plane with a seeded
management token:

```bash
cd apps/control
FENCEPOST_SEED_MGMT_TOKEN=fpm_local_check_token_000000 uv run python -m fencepost_control.seed
uv run uvicorn fencepost_control.main:app --port 8000
# then: FENCEPOST_TOKEN=fpm_local_check_token_000000 uv run fencepost-mcp
```
