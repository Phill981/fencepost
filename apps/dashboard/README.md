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

| Route             | Screen   | Contents                                                                                                                                                                                |
| ----------------- | -------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/`               | Overview | 4 stat tiles (requests, automated %, blocked, est. cost saved) · stacked verdict bars · top-10 families · recently seen families · "Example data" note when the stats are demo payloads |
| `/traffic`        | Traffic  | filterable request table (family, verdict, route, ASN, country, score) with per-row sparkline · signal drawer with the policy that fired · client-side CSV export                       |
| `/bots`           | Bots     | one row per operator family: purpose, verified badge, requests, trend, per-family action dropdown, operator docs link                                                                   |
| `/policies`       | Policies | site default action matrix (6 family groups × 5 actions) · ordered route rules with monitor/enforce toggles · allowlist tab · plain-language diff preview before publish                |
| `/install`        | Install  | framework tabs (Next.js, FastAPI/ASGI, Cloudflare Worker) with copyable snippets · masked site key with reveal/rotate · SDK heartbeat, version, fast-path table version                 |
| `/alerts`         | Alerts   | rule CRUD for every kind (system alerts paused, not deleted) · email/Slack destinations with test sends · filtered, paged history                                                       |
| `/billing`        | Billing  | plan card, monthly usage meter, spend cap, invoices (Stripe portal), trial countdown                                                                                                    |
| `/settings`       | Settings | org name · members, roles, invites · sites (rename, typed-confirm delete) · data region · mgmt tokens (expiry, secret once) · audit log                                                 |
| `/invite/<token>` | Invite   | accept an org invite as the signed-in invited user; signed out → `/login?next=…`                                                                                                        |

## Sign-in and onboarding

Outside the app shell (`src/routes/(auth)`): `/login` (magic link; "Continue
with GitHub" when `/auth/config` reports it), `/signup` (email, name,
organisation, terms/privacy checkbox), a "check your inbox" state, the link
landing `/login/verify` (expired / used / invalid states, and the two-factor
code step for accounts with TOTP on, also reached as `/login/verify?mfa=1`
after GitHub) and `/onboarding`.

Every mutating control-plane call (`src/lib/api/*.ts`, incl. `auth.ts` and
`request.ts`) sends `credentials: 'include'` and `X-CSRF-Token` from
`src/lib/api/csrf.ts`: the readable `fp_csrf` cookie when the dashboard shares
the control plane's origin, else the `csrf_token` returned by `/auth/me`,
`/auth/verify` and `/auth/mfa/verify`. Without it the control plane answers 403
(`apps/control/README.md`, "Sessions, cookies, CSRF, rate limits").

The `(app)` shell's guard (`src/lib/auth/guard.ts`): without
`PUBLIC_CONTROL_URL`, or when the control plane is unreachable, it renders on
mock data as before; in open lab mode (`FENCEPOST_OPEN_DASHBOARD=1`) it renders
without a session; otherwise no session → `/login?next=<page>` (same-origin
paths only, `src/lib/auth/next.ts`), and a user whose orgs have no site →
`/onboarding`. Sign out is in the user menu at the bottom of the rail.

The wizard (org → site with data region → API key shown once → install
snippets → "first event" poll of `/sdk/status`, with "skip for now") derives its
step from the control plane plus the step saved in localStorage
(`src/lib/onboarding/wizard.ts`), so a reload resumes where the user left off.

Emails are never sent in dev: when the control plane runs with
`FENCEPOST_ENVIRONMENT=dev`/`test`, the check-your-inbox screen shows a dashed
"dev only" button that opens the link directly.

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
