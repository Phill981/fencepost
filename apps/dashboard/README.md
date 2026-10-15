# Fencepost dashboard

SvelteKit customer dashboard for Fencepost, the hosted AI-scraper filtering
service. Svelte 5 + SvelteKit 2 + TypeScript + Tailwind CSS v4, with
hand-rolled inline-SVG charts (line/stacked bar/sparkline) and a design-token
system in `src/lib/styles/tokens.css` — "a well-set technical report, not a
security operations centre".

## Run

From the repo root:

```sh
pnpm install
pnpm --filter dashboard dev      # http://localhost:5173
```

The typed API client (`src/lib/api/`) calls the control plane at
`PUBLIC_CONTROL_URL` (`/api/v1/...`). When that env var is unset — the default,
see `.env.example` — or the control plane is unreachable, every call falls back
to the deterministic mock module (`src/lib/api/mock.ts`), so `pnpm dev` demos
the full product standalone.

Other scripts (run with `pnpm --filter dashboard <script>`):

| script    | what it does                        |
| --------- | ----------------------------------- |
| `build`   | production build (static SPA)       |
| `preview` | serve the production build          |
| `test`    | vitest (mock API, CSV, policy diff) |
| `lint`    | prettier --check + eslint           |
| `check`   | svelte-check (type checking)        |
| `format`  | prettier --write                    |

## Screen map

| Route       | Screen   | Contents                                                                                                                                                                 |
| ----------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `/`         | Overview | 4 stat tiles (requests, automated %, blocked, est. cost saved) · stacked verdict bars · top-10 families · recently seen families                                         |
| `/traffic`  | Traffic  | filterable request table (family, verdict, route, ASN, country, score) with per-row sparkline · signal drawer with the policy that fired · client-side CSV export        |
| `/bots`     | Bots     | one row per operator family: purpose, verified badge, requests, trend, per-family action dropdown, operator docs link                                                    |
| `/policies` | Policies | site default action matrix (6 family groups × 5 actions) · ordered route rules with monitor/enforce toggles · allowlist tab · plain-language diff preview before publish |
| `/install`  | Install  | framework tabs (Next.js, FastAPI/ASGI, Cloudflare Worker) with copyable snippets · masked site key with reveal/rotate · SDK heartbeat, version, fast-path table version  |
| `/alerts`   | Alerts   | rules (new family, spike, block-rate change) · Slack/email destinations · event log                                                                                      |
| `/billing`  | Billing  | plan card, monthly usage meter, spend cap, invoices (Stripe portal), trial countdown                                                                                     |
| `/settings` | Settings | members, sites, data region, retention, management-API tokens, delete org (typed confirm)                                                                                |

## Legal pages

`/legal/imprint` (Impressum), `/legal/terms` (AGB) and `/legal/privacy`
(Datenschutzerklärung) are **templates, not legal advice**, and must be
reviewed by an Austrian lawyer before launch. German is the primary text,
`?lang=en` shows the English version. Every operator detail comes from one
object, `src/lib/legal/company.ts`: fill it once (and the matching
`FENCEPOST_COMPANY_*` settings of the control plane for the email footer).
`src/lib/legal/legal.test.ts` ties the text to the product (trial/grace days,
overage, cookie and local-storage names), so a product change that makes the
policy wrong fails the tests.

## Keyboard

- `/` focuses the search field on screens that have one
- `g` then `o` / `t` / `b` / `p` jumps to Overview / Traffic / Bots / Policies
- `Esc` closes drawers

## Conventions

- All colors, type sizes (12/13/15/20/28), radius (4px) and density values come
  from the custom properties in `src/lib/styles/tokens.css`; Tailwind is used
  for layout only.
- Inter for UI, JetBrains Mono for anything that is data.
- No shadows, no pills, no chart libraries; depth comes from `--rule` borders
  and `--bg-panel` fills.
- Monitor mode renders with dashed borders and "would have" labels.
- Every destructive or enforcing change shows a one-line plain-language summary
  (`ConfirmLine`, or the policy diff preview from `src/lib/utils/diff.ts`)
  before it commits.
