# Fencepost dashboard

SvelteKit customer dashboard for Fencepost, the hosted AI-scraper filtering
service. Svelte 5 + SvelteKit 2 + TypeScript + Tailwind CSS v4, with
hand-rolled inline-SVG charts (line/stacked bar/sparkline) and a design-token
system in `src/lib/styles/tokens.css` (the visual system is described in
`DESIGN.md`: warm cream and sage, layered surfaces, Inter for words and
JetBrains Mono for data).

## Run

From the repo root:

```sh
pnpm install
pnpm --filter dashboard dev      # http://localhost:5173
pnpm dev:split                   # website on localhost:5173, product on app.localhost:5173, admin on admin.localhost:5173 + control plane ("Two hosts")
```

The typed API client (`src/lib/api/`) calls the control plane at
`PUBLIC_CONTROL_URL` (`/api/v1/...`) through `src/lib/api/live.ts`. Product
screens exist only for a signed-in user: without `PUBLIC_CONTROL_URL` the
`(app)` shell shows "not connected", an unreachable control plane shows
"not reachable" with a retry, and no session means `/login`. A failed data
call never falls back to mock data: it throws, a 401 signs the shell out and
anything else shows a "could not be loaded" banner with a retry
(`src/lib/api/health.svelte.ts`). The deterministic mock module
(`src/lib/api/mock.ts` and the per-screen mocks) only answers when no control
plane is configured, i.e. in unit tests; use `pnpm dev:split` (or the sim
lab) to see the product with data.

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

| Route             | Screen   | Contents                                                                                                                                                                                                                                                                                                                                                         |
| ----------------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/`               | Overview | 4 stat tiles (requests, automated %, blocked, est. cost saved) · stacked verdict bars · top-10 families · recently seen families · "Example data" note when the stats are demo payloads                                                                                                                                                                          |
| `/traffic`        | Traffic  | filterable request table (family, verdict, route, ASN, country, score) with per-row sparkline · signal drawer with the policy that fired · client-side CSV export                                                                                                                                                                                                |
| `/bots`           | Bots     | one row per operator family: purpose, verified badge, requests, trend, per-family action dropdown, operator docs link                                                                                                                                                                                                                                            |
| `/policies`       | Policies | site default action matrix (6 family groups × 5 actions) · ordered route rules with monitor/enforce toggles · allowlist tab · plain-language diff preview before publish                                                                                                                                                                                         |
| `/install`        | Install  | framework tabs (Next.js, FastAPI/ASGI, Cloudflare Worker) with copyable snippets · masked site key with reveal/rotate · SDK heartbeat (connected · stale after 10 min without a report · never seen; also on Overview and Portfolio), version, fast-path table version                                                                                           |
| `/alerts`         | Alerts   | rule CRUD for every kind (system alerts paused, not deleted, routed to the owner and/or destinations) · email/Slack/signed-webhook destinations with test sends, webhook secret shown once + rotate, delivery log · filtered, paged history                                                                                                                      |
| `/monetize`       | Monetize | pay-per-crawl (beta, Growth+): pricing, ledger by family · monthly statements per crawler operator (`src/lib/api/statements.ts`): billable = Web Bot Auth signed + verified + charged, informational 15 % commission, not-billable counts, receipts paged 100 at a time, CSV (every receipt) and PDF links straight to the control plane in the current language |
| `/billing`        | Billing  | plan card, monthly usage meter, spend cap, invoices (Stripe portal), trial countdown                                                                                                                                                                                                                                                                             |
| `/settings`       | Settings | left section nav · your account: profile, email address, 2FA, sessions, notifications, language and region, your data · organization: company, name + data region, members, sites, mgmt tokens, audit log, sharing                                                                                                                                               |
| any app route     | Tour     | first-login tour overlay (`src/lib/tour`, see "First-login tour"); "Replay tour" in the user menu and the rail's help row                                                                                                                                                                                                                                        |
| `/invite/<token>` | Invite   | accept an org invite as the signed-in invited user; signed out → `/login?next=…`                                                                                                                                                                                                                                                                                 |

## Sign-in and onboarding

Outside the app shell (`src/routes/(auth)`), all in one two-column layout
(`src/lib/components/auth/AuthShell.svelte`: the form on the left, a calm
product panel on the right) with a progress indicator Account → Company →
Setup (`SignupProgress.svelte`):

1. `/signup` — business email, first and last name, terms + privacy (required),
   newsletter (optional, off). "Continue with GitHub" needs the terms ticked
   first and carries the consent through the round trip. Nothing exists until
   the emailed link is opened.
2. `/signup/company` — reached from the link (the account exists, its org
   does not; the `(app)` guard keeps such an account here): company name,
   website (becomes the first site), country (searchable combobox,
   `CountrySelect.svelte`, names from `Intl.DisplayNames`, EU marked), VAT ID
   for EU/GB/CH/NO with the country's format as hint and inline check
   (`src/lib/signup/vat.ts`, format only), role and size as chips (real
   radios), goals as chips (checkboxes), "how did you hear about us". Accounts
   a sign-in link or GitHub created also give their names and the consent
   here. Billing address and tax details come only at checkout.
3. `/onboarding` — site (prefilled from the website, region from the country)
   → key → install → first event → plan.

Plus `/login` (magic link; "Continue with GitHub" when `/auth/config` reports
it), the "check your inbox" state (resend with a 30 s cooldown, "wrong email?
change it", the dev-only link button only when `/auth/config` says
`dev_links`), the link landing `/login/verify` (expired / used / invalid
states, the two-factor code step, also `/login/verify?mfa=1` after GitHub;
a link this browser did not ask for — `src/lib/auth/requested-link.ts`
remembers requests for 20 minutes — first shows "Sign in with this link? …
as {email}" from `POST /auth/verify/preview` and waits for a click, against
login CSRF)
`/unsubscribe` (notification emails; signed in, it links to Settings →
Notifications) and `/email-change?token=` (confirms a new address, works
signed out). Field checks mirror the control
plane (`src/lib/signup/validate.ts`: email normalisation incl. IDN,
throwaway domains, names, website); the server's `{code, field, message}`
errors land on the matching field.

Every mutating control-plane call (`src/lib/api/*.ts`, incl. `auth.ts` and
`request.ts`) sends `credentials: 'include'` and `X-CSRF-Token` from
`src/lib/api/csrf.ts`: the readable `fp_csrf` cookie when the dashboard shares
the control plane's origin, else the `csrf_token` returned by `/auth/me`,
`/auth/verify` and `/auth/mfa/verify`. Without it the control plane answers 403
(`apps/control/README.md`, "Sessions, cookies, CSRF, rate limits").

The `(app)` shell's guard (`src/lib/auth/guard.ts`) renders nothing of the
product (not even the rail) until `/auth/me` answers: no control plane →
"not connected", unreachable → "not reachable" with a retry, no session →
`/login?next=<page>` (same-origin paths only, `src/lib/auth/next.ts`), sign-up
step 2 open → `/signup/company`, no site yet → `/onboarding`. There is no
mock or open mode. Sign out is in the user menu at the bottom of the rail.

### Settings: the account area

`/settings` is one page with a sticky left nav (`SettingsNav.svelte`,
anchors, the section in view marked `aria-current="location"`) in two groups.
Sections live in `src/lib/components/settings/`; confirmations are toasts
(`$lib/toast.svelte.ts`, one polite live region), errors stay inline next to
the field; forms show "Unsaved changes" with Discard/Save.

Your account (`src/lib/api/account.ts`, apps/control `api/account.py`):

- **Profile** — initials avatar (`$lib/account/initials.ts`, also the top
  bar), first/last name, job role, "how did you hear about us"; the email is
  shown read-only. The first save stores the browser's time zone.
- **Email address** — request a change: a 15-minute link goes to the new
  address; until it is opened the pending address is shown with "Cancel
  change". Asking needs re-authentication: with two-factor on a current
  code (an extra field), otherwise a sign-in from the last 15 minutes (else
  the section offers "Email me a sign-in link" to the current address).
  `/email-change` confirms (also signed out), every other session of the
  account ends and the old address is told.
- **Two-factor authentication** — QR + manual key, verify, recovery codes
  shown once with copy and download, new codes, turn off (`#two-factor`).
- **Sessions** — device from the User-Agent family
  (`$lib/account/device.ts`), the /24 or /48 network, signed in / last active,
  this session marked; sign out one, or all others.
- **Notifications** — the all-notifications switch (what the one-click
  unsubscribe turns off), one switch per kind in four groups (alert rules,
  scans, reports, billing reminder), the always-sent mail listed, the
  newsletter with its timestamp.
- **Language and region** — "Language (emails and app)" switches the UI at
  once and is stored on the account where the control plane supports `PATCH
/auth/me {locale}` (older ones: this browser only); the time zone (IANA,
  grouped, with offsets, `$lib/account/timezones.ts`) is stored on the account
  and used by `fmtDate`/`fmtDateTime`/`fmtClock` (`setDisplayTimeZone`; chart
  buckets stay UTC).
- **Your data** — JSON download of the account's data; "Delete my account":
  refused while you are the only owner of an org with other members (pick a
  member and "Make owner" right there), orgs only you belong to are listed and
  need a tick, then the typed email (and a 2FA code with MFA on); afterwards
  `/login?deleted=1`.

Organization: Company (validated like step 2; members see it read-only),
name and data region, "Require two-factor authentication" (owners with
two-factor on; grace period none / 7 / 14 days; `#require-mfa`), members (with
each member's two-factor status), sites, management tokens, audit log, public
report, benchmarks and white label. "Data-subject requests by IP address"
(`#data-requests`, owners; `$lib/components/IpPrefixPanel.svelte`, also on the
admin panel's org page): an address or /24 / /48 → dry-run counts per site in
its own region (or "no analytics store configured" — never a fake zero) → type
the network → delete → download the JSON confirmation.

When an org requires two-factor and its deadline has passed, the (app) shell
renders only the enrolment screen (`mfaLocked` in `$lib/auth/guard.ts`, also
triggered by a 403 `org_mfa_required` from any data call via
`controlHealth.mfaRequired`) until two-factor is on; during the grace period a
banner links to `/settings#two-factor`. The control plane enforces the rule
itself.

The wizard (site with data region → API key shown once → install
snippets → "first event" poll of `/sdk/status`, with "skip for now" → plan)
derives its step from the control plane plus the step saved in localStorage
(`src/lib/onboarding/wizard.ts`), so a reload resumes where the user left off.

### Choosing a plan

Prices, volumes, site limits and the feature matrix are not written in the
dashboard: `src/lib/plans/catalog.json` is generated from the control plane's
`services/plans.py` (a control-plane test fails when it drifts) and
`src/lib/marketing/pricing.ts` builds the tier cards, the comparison table,
the overage / commission / trial notes and the terms' plan list from it, in
English and German. Only the copy (CTAs, FAQ, support labels) is per language.

Gated screens never dead-end: the app layout loads `GET /api/v1/plan` (again
on every site switch, `src/lib/plans/store.svelte.ts`) and `UpgradeHint`
shows "X is part of the Y plan" with "Upgrade to Y" (`/billing?checkout=y`)
and "Compare plans". Policies disables switching to enforce on Free (switching
back to monitor stays possible) and shows a refused publish (402) with the
same link; Monetize, Analytics check, Alerts, Portfolio, benchmarks /
recommendations and White-label show the hint instead of loading data. The
server is the authority (`require_feature`); without a control plane (demo)
nothing is gated.

Every pricing button (`/pricing`, data in `src/lib/marketing/pricing.ts`,
logic in `src/lib/onboarding/plan.ts`) leads into the purchase flow:

- a visitor goes to `/signup?plan=starter|growth|agency` (Free: `/signup`). The
  sign-up form shows the plan with its price excl. VAT and sends `plan` to the
  control plane, which stores it on the new org as `intended_plan` — inside the
  signed link, so it survives the link being opened in another browser;
- someone already signed in (the page asks `/auth/me`) sees "Choose <plan>" and
  goes to `/billing?checkout=<plan>`: the Billing screen opens that checkout
  at once for an owner without a subscription, opens the portal on that plan
  for a subscribed org (never a second checkout), and otherwise explains why
  (Free, non-owner, already on the plan).

The wizard's last step shows the chosen plan (price, VAT note, features), a
select to change it (persisted via `PATCH /orgs/{id}`) and a link to the
comparison. Starter and Agency continue to the (Fake)Stripe Checkout; Growth is
the trial plan, so a new org sees "you're on the 14-day Growth trial, upgrade
any time" instead — its checkout is deferred to Billing ("Keep Growth", the
trial-ending email). Free has nothing to pay; a subscribed org is sent to
"Manage billing"; a member or admin is told only an owner can buy.

No dead ends: "← Back" in Checkout returns to the plan step
(`/onboarding?status=cancelled`) or to Billing
(`/billing?status=cancelled&plan=<plan>`) with the plan still selected and a
"Try again"; a declined card shows the error on the Checkout page and keeps
the form; success lands on `/billing?status=success` with "<plan> is now
active", the invoice and a link back to Overview.

Emails are never sent in dev: when the control plane runs with
`FENCEPOST_ENVIRONMENT=dev`/`test`, the check-your-inbox screen shows a dashed
"dev only" button that opens the link directly.

### First-login tour

`src/lib/tour/` walks a new user through the dashboard once: ten coach-mark
cards (site switcher, stat tiles, classification chart, Traffic, Policies'
monitor → enforce switch, Bots, Alerts, Billing, Settings, and a closing card
linking to Install and the docs), each a spotlight cut out of a scrim (SVG
mask) with the card placed next to it. The tour navigates between pages
itself, waits for a step's target (`data-tour="…"` attributes on the pages;
the data lands asynchronously) and skips a step whose target never appears;
the step is kept in `sessionStorage`, so a reload resumes the same card.

- Trigger: once per account (product screens only exist with a session): the `(app)` layout starts it when `/auth/me` reports
  `tour_completed_at: null`, after every navigation, except on a Checkout or
  portal return (`/billing?status=…`), where the banner is read first and the
  tour starts on the next page. Finishing (Done) or dismissing (Esc, "Skip
  tour") posts `POST /auth/tour {state}`; `localStorage['fencepost.tour.done']`
  only caches that per user in case the call fails. "Replay tour" (user menu
  and the rail's help row) runs it again without recording anything.
- Keyboard: Tab stays inside the card, Enter or → next, ← back, Esc ends;
  focus returns to the opener. Every step is announced in a live region.
  Travel between spotlights is a short `requestAnimationFrame` tween; with
  `prefers-reduced-motion` it jumps.
- Texts: `src/lib/i18n/messages/tour.ts` (en + de); the step list is
  `src/lib/tour/steps.ts`, the placement maths `geometry.ts` (unit-tested in
  `tour.test.ts`), the auto-start rules `persist.ts`.

## Two hosts: website and product

Production serves the website on `fencepost.dev` (landing, docs, pricing,
radar, bot directory, guides, legal, status, public reports `/r/*`) and the
product on `app.fencepost.dev` (login, signup, onboarding, invites,
FakeStripe and every app screen) — **one build** behind one nginx. Two public
settings switch it on; with either unset (or both equal) the dashboard runs on
one origin exactly as before, without any redirect:

| Setting           | Example                     | Read                                                                      |
| ----------------- | --------------------------- | ------------------------------------------------------------------------- |
| `PUBLIC_SITE_URL` | `https://fencepost.dev`     | at runtime (`$env/dynamic/public`, i.e. `/_app/env.js`) and at build time |
| `PUBLIC_APP_URL`  | `https://app.fencepost.dev` | the same; the build values also set `SITE_ORIGIN` (canonical/OG, sitemap) |

How a page ends up on its host (`src/lib/hosts/`):

- `routes.ts` classifies a path: the `(app)` and `(auth)` groups, `/invite`
  and `/fake-stripe` are `app`; the `(marketing)` group (incl. `/r/*`) and
  `/sitemap.xml` are `site`; anything else (a 404) stays where it is. `/bots`
  is the product's Bots screen, `/bots/<slug>` a directory page. A test checks
  the list against the route folders.
- `hooks.server.ts` puts an inline script into every HTML page the build
  writes (the SPA shell and each prerendered page): before first paint it
  hides the page and `location.replace`s it with the same path, query and
  hash on the right host — no flash, no history entry. It uses the build's
  values; a unit test runs it against the same cases as `hostRedirect`.
- The root `+layout.ts` load does the same with the runtime values and
  blocks rendering until the browser has left; `beforeNavigate` turns a
  client-side navigation to the other host into a full page load
  (`location.assign`, so Back works). The app origin's bare `/` opens
  `/overview`. Only the two configured origins are touched (an IP, a preview
  host or a health check is left alone).
- Links that obviously cross are absolute (`appHref`, `siteHref`,
  `hostHref`): the header and footer "Sign in" (`/login`) and "Get started"
  (`/signup`) — "Anmelden" / "Registrieren" in German — the landing CTAs and
  product tour ("Sign in to open it"), pricing buttons (`/signup?plan=…`, `/billing?checkout=…`),
  the docs/pricing/legal links in the app and auth shells, links inside docs
  text. Signing out lands on the website's `/`.
- `next=` stays a relative path (`src/lib/auth/next.ts`): it is only ever
  read on the app host, and an absolute URL — even to the app itself — is
  refused.

Cookies: in production the control plane stays on `control.<domain>`; site,
app and control are one _site_ (`<domain>`), so the `SameSite=Lax`
`__Host-fp_session` cookie travels on the SPA's `credentials: 'include'`
calls from both hosts (`docs/deploy/coolify.md`).

### Locally: `localhost` + `app.localhost`

```sh
pnpm dev:split          # repo root: uvicorn :8000 + vite :5173 (scripts/dev-split.sh)
```

Open **http://localhost:5173** (website) and **http://app.localhost:5173**
(product; sign up there, the sign-in link is the dashed "dev only" button).
`FP_DASH_PORT` / `FP_CONTROL_PORT` change the ports.

- `*.localhost` is loopback in Chrome and Firefox without any setup. Safari
  uses the system resolver; macOS 15 answers `app.localhost` with `::1` and
  `127.0.0.1` on its own (checked with `dscacheutil -q host -a name
app.localhost`). On an older macOS that does not, add
  `127.0.0.1 app.localhost` to `/etc/hosts`.
- `localhost` and `app.localhost` are different sites, and so is
  `localhost:8000` for `app.localhost` — a `SameSite=Lax` cookie set by
  the control plane on :8000 would never reach it. So in this mode the
  browser does not call :8000: `PUBLIC_CONTROL_URL=/_control`, and Vite
  proxies `/_control/*` to the control plane (`vite.config.ts`,
  `FP_DEV_CONTROL_PROXY`) on whichever host the page is on. The session
  cookie is first-party on `app.localhost`; the prefix keeps clear of the
  SPA's own `/r` and `/fake-stripe` routes. The website on `localhost` has no
  session of its own (the pricing page shows the visitor buttons) — in
  production it shares the app's.
- `server.allowedHosts: ['.localhost']` lets Vite answer `app.localhost`.

The sim lab does the same with nginx (`sim/nginx.conf`, `/_control/`):
website http://localhost:8080, product http://app.localhost:8080. The e2e
`split` project (`tests/e2e/specs/split.spec.ts`) runs the production shape:
`site.test`, `app.site.test` and `control.site.test`, mapped to 127.0.0.1
by Chromium's `--host-resolver-rules`.

## Admin panel: the third host

The `(admin)` route group (everything under `/admin`) is the operator's panel:
live KPIs (users and orgs, activation funnel, revenue, usage, system), users
and organisations with their actions, the admin audit log, the legal
documents editor, the company profile and the legal-update broadcasts. It
talks only to `/admin/v1/*` of the control plane (`src/lib/admin/api.ts`, no
mock fallback) and needs an admin whose session passed TOTP in the last 8
hours: the shell (`(admin)/admin/+layout.svelte`) shows sign-in, "enrol
two-factor in Settings first" (link to the app host), a code step-up, or the
panel.

| Setting            | Example                       | Effect                                                         |
| ------------------ | ----------------------------- | -------------------------------------------------------------- |
| `PUBLIC_ADMIN_URL` | `https://admin.fencepost.dev` | `/admin/*` lives there, and that host serves nothing else      |
|                    | (empty)                       | `/admin` is served on the product host like any other app page |

`routes.ts` classifies `/admin/*` as `admin`; `hostRedirect` and the pre-paint
guard send it to the admin origin and everything else on that origin to the
site or app host (its bare `/` opens `/admin`). Admin sign-in links point at
`<admin>/admin/login/verify` (control plane `FENCEPOST_ADMIN_URL`). Locally
`pnpm dev:split` serves it on http://admin.localhost:5173 (own `/_control`
proxy, so the admin host has its own first-party session); the sim lab on
http://admin.localhost:8080.

Tables (`src/lib/admin/DataTable.svelte`) search, sort, page and export every
matching row as CSV in the browser; charts reuse `LineChart`/`StatTile` and a
one-series `BarList`. The legal editor edits the structured `LegalDoc`
blocks, previews with the real `LegalPage` (preview mode), shows a line diff
against the published version and publishes both languages as one version.

## Marketing site: prerendered pages

The app is an SPA (`ssr = false` in the root layout), except for the public
pages that must be indexable. These set `prerender = true; ssr = true` in their
`+page.ts`, so the build writes real HTML with title, description, canonical,
hreflang alternates and OpenGraph/Twitter tags with an image card
(`src/lib/marketing/SeoHead.svelte`) and the page hydrates into the SPA:

| Route                             | Content                                                                                                                                                                                                              |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/`, `/pricing`                   | landing page and pricing                                                                                                                                                                                             |
| `/docs`, `/docs/<slug>`           | the docs (German chrome and German bodies where `src/lib/docs/de.ts` has them; reference bodies English with a note)                                                                                                 |
| `/crawlers`                       | bot directory index (the operator table, each family linked to its page)                                                                                                                                             |
| `/bots/<slug>`                    | one page per `packages/bots/bots.json` family (`src/lib/marketing/directory.ts`): operator, purpose, tokens, verification, published ranges, default policy, robots.txt and middleware lines                         |
| `/radar`                          | Scraper Radar: robots.txt + llms.txt of any domain against the catalog via `GET /public/radar` (apps/control README "Public website endpoints"); `?d=<domain>` is the shareable result URL, read in the browser only |
| `/agencies`                       | the Agency Engine pitch + waitlist form → `POST /public/agency-inquiry` (console emailer); a `mailto:` only once `company.ts` has a real address; built only while `SHOW_AGENCIES` is on (also `/de/agencies`)       |
| `/gdpr`                           | GDPR-first page; every claim mirrors `/docs/privacy` and `/docs/trust`                                                                                                                                               |
| `/resources`, `/resources/<slug>` | guides (`src/lib/resources/guides.ts`, en + de, docs block model, catalog counts computed at build time, no invented statistics)                                                                                     |
| `/de/…`                           | every page above in German (see "Language URLs")                                                                                                                                                                     |
| `/og/<en\|de>/<key>.png`          | the OG image cards (see "OG image cards")                                                                                                                                                                            |
| `/sitemap.xml`                    | every public page in both languages with `xhtml:link` hreflang alternates (`src/lib/marketing/sitemap.ts`); `static/robots.txt` points at it                                                                         |

Notes:

- The public origin for canonical/OG URLs is `SITE_ORIGIN` in
  `src/lib/marketing/site.ts`: `PUBLIC_SITE_URL` at build time (prerendering
  has no dynamic env), else `https://fencepost.dev`.
- `/` is prerendered, so the SPA shell is `build/spa.html` (adapter-static
  `fallback`), not `index.html`. Prerendered files are `<path>.html`;
  `nginx.conf` and `sim/nginx.conf` have `try_files $uri $uri.html
$uri/index.html /spa.html` (no `$uri/`: `/de` is both `de.html` and a
  directory, which would answer 403), the `/r/*?view=1` rewrite goes to
  `/spa.html`, and `tests/e2e/support/serve-dashboard.mjs` resolves in the
  same order.
- `/bots` itself is the product's Bots screen, which is why the directory
  index stays at `/crawlers`.
- Never read `$env/dynamic/public` at module level in these pages (it does not
  exist while prerendering); `src/lib/api/public.ts` reads it per call.

### Language URLs

The pages above live in `src/routes/(marketing)/[[lang=lang]]/` (matcher
`src/params/lang.ts` accepts only `de`): English unprefixed, German under
`/de` (`/de`, `/de/pricing`, `/de/bots/gptbot`, `/de/docs/nextjs`). Each
`+page.ts` lists both URLs as prerender entries (`LANG_ENTRIES`).
`$lib/marketing/lang.ts` holds the rules:

- On a localized page **the URL decides the language**: the root load (in the
  browser, before hydration) and the marketing layout (while prerendering)
  call `useLocaleForView(urlLocale(path))`; `hooks.server.ts` writes
  `<html lang>` and the `%fp.pagelang%` value that keeps the pre-paint script
  in `app.html` from overriding it. A stored choice is still saved
  (`setLocale`) but not shown while the page fixes its language; leaving the
  website for the product restores the visitor's own language
  (`releaseViewLocale`).
- The language switch on these pages is a pair of links to the two URLs
  (`LanguageSwitch` with `hrefs`); the click also stores the choice.
- A different stored or browser language gets a dismissible suggestion
  (`LangSuggest.svelte`, in the suggested language, dismissal kept in
  `localStorage['fencepost-lang-hint']`), never a redirect.
- Internal links go through `localHref()` (also docs inline links, docs
  search, guide links) and links from the product to the website through
  `siteLink()` (`siteHref` in the current language), so a German reader stays
  on `/de/…`.
- Legal pages, `/status` and public reports (`/r/*`) keep one URL and follow
  the UI language as before; the product and admin hosts are unaffected
  (`/de` and `/og` are `site` routes in `src/lib/hosts/routes.ts`).
- `SeoHead` writes the canonical of the page's own language, hreflang `en`,
  `de` and `x-default` (= English), `og:locale` + alternate.

### OG image cards

One 1200×630 PNG per page and language for the landing page, pricing, the
index pages (`/crawlers`, `/resources`, `/docs`, `/radar`, `/gdpr`, and
`/agencies` while public), every directory family and every guide; docs
pages use the docs card. `$lib/marketing/og.ts` lists the cards and their
text (from the catalogue, so German cards are German); the prerendered
endpoint `src/routes/og/[lang=locale]/[key].png/+server.ts` renders them at
build time with `$lib/server/og.ts`: satori lays out the card (light theme
tokens, the brand lockup from `src/lib/brand`, Inter from `@fontsource/inter`)
and `@resvg/resvg-wasm` rasterizes it, no system libraries (~0.3 s per card,
about 11 MB in `build/og`). `SeoHead` sets `og:image` (+ size and alt),
`twitter:image` and `twitter:card=summary_large_image`.

## Security headers and CSP

Every HTML page the build writes (prerendered website pages and
`spa.html`) gets a Content Security Policy as a `<meta>` tag right after
`<meta charset>` (`src/hooks.server.ts`, `src/lib/csp.ts`):
`script-src 'self'` plus the sha256 of each inline script in that page (the
pre-paint theme/locale script, the host guard, SvelteKit's bootstrap — they
differ per page, so every page has its own hashes), `connect-src` this origin
plus the origins of `PUBLIC_CONTROL_URL` and `PUBLIC_DECIDE_URL` as the build
sees them, plus any origin in `FENCEPOST_CSP_CONNECT_SRC` (space or comma
separated; the e2e build sets it because one bundle there serves three
control planes), `img-src 'self' data: blob: https:` (white-label logos),
`object-src 'none'`, `base-uri 'self'`. A new inline script needs nothing:
its hash is computed at build time. A new browser call to another origin
needs that origin in the build env. `vite dev` sends no CSP.

nginx (`nginx.conf`) adds the header part a meta tag cannot carry
(`frame-ancestors 'none'`, `form-action 'self'`, `object-src`, `base-uri`)
and HSTS, `X-Frame-Options`, `nosniff`, `Referrer-Policy`,
`Permissions-Policy`, `X-Robots-Tag` (admin host) and `Cache-Control:
no-cache` for HTML, through one snippet (`nginx-headers.conf`, copied to
`/etc/nginx/snippets/`) that every `location` with an `add_header` of its own
includes again — nginx drops inherited `add_header` lines otherwise
(`src/lib/csp.test.ts` checks it). `/_app/env.js` and `/_app/version.json`
are `no-cache`, `/_app/immutable/` is cached for a year. The `/r/<token>`
preview the control plane answers gets its own policy that allows exactly
its redirect script (the hash is tested against `report_render.py`).
`tests/e2e/specs/csp.spec.ts` fails on any `securitypolicyviolation` on key
pages of all three hosts.

The image is `nginxinc/nginx-unprivileged` (stable, pinned by digest): nginx
runs as uid 101 and listens on **8080**. The trailing-slash redirect
(`/de/` → `/de`) only captures plain path characters, so `/%5Cevil.com/`
cannot turn into `Location: /\evil.com`.

Docs and legal texts are inline Markdown-ish strings (`src/lib/docs/inline.ts`):
a `[label](href)` becomes a link only for `https:`, `mailto:`, `#anchor` or a
path on this site (not `//host`); anything else (`javascript:`, `data:`, …)
renders as its label. The control plane refuses such targets when a legal
text is saved in the admin panel.

## Legal pages

`/legal/imprint` (Impressum), `/legal/terms` (AGB) and `/legal/privacy`
(Datenschutzerklärung) are **templates, not legal advice**, and must be
reviewed by an Austrian lawyer before launch. The German text is
authoritative. The pages follow the UI language (see "Languages"); an
explicit `?lang=de` / `?lang=en` still wins, for shareable links, and switches
the site chrome for that view without storing the choice. Every operator detail comes from one
object, `src/lib/legal/company.ts`, or — once edited — from the company profile
in the admin panel.

The texts are versioned in the control plane (`legal_documents`, edited in
the admin panel). The bundled texts here are the first published version
(`2026-10-20`): `src/lib/legal/live.test.ts` writes them, with `{{key}}`
placeholders for the company fields, to
`apps/control/src/fencepost_control/legal_seed.json`
(`UPDATE_LEGAL_SEED=1 pnpm test` after changing a text here). The pages stay
client-rendered (they are `noindex`, so prerendering buys no SEO): they render
the bundled text at once and swap in the latest published version from `GET
/public/legal/{document}?locale=` (`LiveLegalPage.svelte`); with the control
plane unreachable the bundled text stays. The landing page's trust section and
`/agencies` read the company profile from `GET /public/company` the same way.
After a material change to the terms or the privacy policy the app shows a
blocking dialog (`ReacceptModal.svelte`) until the user accepted the new
version.
`src/lib/legal/legal.test.ts` ties the text to the product (trial/grace days,
overage, cookie and local-storage names), so a product change that makes the
policy wrong fails the tests.

## Languages

English and German (formal "Sie"). Everything lives in `src/lib/i18n/`:

- `messages/*.ts` — one module per screen group, each exporting `en` and a
  `de` typed against it (`Translation<typeof en>`), so a missing or extra key
  is a type error; `i18n.test.ts` checks the same at runtime plus identical
  `{placeholders}` and plural shapes. `catalogue.ts` merges them.
- `t(key, params)` — `{name}` interpolation (numbers are formatted for the
  locale), plurals via `{ one, other }` picked by `Intl.PluralRules` on
  `count`. `labelMap()` / `labelList()` build label tables whose values follow
  the locale (`VERDICT_LABELS[v]` keeps working and stays reactive).
- Locale: the stored choice (`localStorage['fencepost-locale']`, guarded) >
  `navigator.languages` > English. Signed in, the account's `locale`
  (`/auth/me`) wins at sign-in, and every switch is saved with
  `PATCH /auth/me {locale}` (`src/lib/auth/locale.ts`); that value also picks
  the language of every email. Sign-in, sign-up and invite requests send the
  current locale, so mail to an address without an account matches the page. Switch: the user menu at the bottom of the
  rail, the marketing header (EN/DE) and footer, the auth and FakeStripe top
  bars. `<html lang>` is set before first paint (`app.html`) and on every
  switch. On the website's localized pages the URL decides instead (`/de/…`
  German), see "Language URLs".
- Formatting: `src/lib/utils/format.ts` (`fmtNum`, `fmtInt`, `fmtDec`,
  `fmtPct`, `fmtMoney`, `fmtDate`, `fmtDateTime`, `fmtClock`, `countryName`,
  `timeAgo`) — all Intl, `en-GB` / `de`. Never hand-format a number or date.
- Terminology: `src/lib/i18n/GLOSSARY.md`. Pricing copy is per language in
  `src/lib/marketing/pricing.ts`.

Server-sent texts: the control plane keeps its English for API clients and
sends stable codes and numbers next to it; the dashboard words them. Refusals
carry `code` + `params` (`apierr.*` / `apiparam.*` in
`messages/apierrors.ts`, worded by `src/lib/i18n/server.ts`;
`server-codes.json` is kept current by a control-plane test and checked
against the catalogue here). Alert kinds, rule descriptions, history lines
and test-send notes come from `kind`/`params` (`src/lib/api/alertText.ts`);
benchmark reasons, cohort labels and the consent lists, plan gates, FakeStripe
gateway errors, pay-per-crawl notes and the admin "not measurable" reasons
are worded the same way. A code the dashboard does not know shows the
server's English. Not translated, by design: brand/technical terms (SDK, API,
Webhook, JA4, ASN, header names), statute titles in the legal sources, and
data people typed (names, domains, legal document text).

The leak sweep `tests/e2e/specs/i18n.spec.ts` (+ `i18n.admin.spec.ts`)
renders every route in German and in English and fails on an untranslated
catalogue key or on words of the other language in visible text and
accessible names (`tests/e2e/support/leaks.ts`: word lists, allowlist, what is
skipped: code, elements with their own `lang`, `[data-i18n-skip]`).

### Docs in German

Every docs page is German in German: shell, search (German headings, umlauts
kept) and body. Getting started lives in full in `src/lib/docs/de.ts`; every
other page's German words are in `src/lib/docs/pages/de/<slug>.ts`, laid over
the English page block by block (`pages/de/text.ts`): code samples stay the
English ones (only a code caption can be translated), anchors stay the same,
and a German text that no longer fits the English page's shape fails
`docs/de.test.ts`. When you add or reorder a block on an English page, add
its German counterpart in the same place. A page without German words would
show its English body marked `lang="en"` with the "Nur auf Englisch" note.

## Accessibility

Target WCAG 2.2 AA, checked by `tests/e2e/specs/a11y.spec.ts` (axe-core on
every route, light + dark, English + German, plus menu, drawer, tabs, chart
tables and the skip link; runs in the CI `e2e` job). What the markup
guarantees:

- A skip link is the first Tab stop on every layout; `#main` takes focus.
- Drawers and modals (`Drawer`, the policy wizard, the new-flag modal, the
  3-D Secure dialog) trap focus, close on Escape and return focus to the
  opener (`src/lib/a11y/focusTrap.ts`). The user menu and the flag menu are
  keyboard menus (arrows, Home/End, Escape).
- Tabs (Policies, Blocked, Install snippets) follow the ARIA tab pattern with
  arrow keys (`src/lib/a11y/tabs.ts`).
- Table rows that open a drawer have a real button in the row; scroll
  containers become focusable only while they overflow
  (`src/lib/a11y/scrollRegion.ts`).
- Every chart has a "View as table" toggle and an accessible summary;
  sparklines describe their trend.
- Async results announce themselves (`role="status"` / `aria-live`: loading,
  saves, copy confirmations, "waiting for the first event", status checks).
- Contrast: `--accent` and `--warn` are one step darker than the original
  plan colours so text passes 4.5:1 in light mode (`tokens.css`).
- Motion: a global `prefers-reduced-motion` rule, the canvas/timer
  animations check it in script, and the landing hero has a "Pause
  animations" button for the decision stream, marquee and illustrations
  (WCAG 2.2.2).

Desktop only; phone layouts are out of scope.

## Keyboard

- `/` focuses the search field on screens that have one
- `g` then `o` / `t` / `b` / `p` jumps to Overview / Traffic / Bots / Policies
- `Esc` closes drawers

## Conventions

- The visual system is documented in `DESIGN.md` (v2, 2026): typography
  scale, layered surfaces, radii, shadows, motion and the component set.
  All colors, type sizes, radii, shadows and density values come from the
  custom properties in `src/lib/styles/tokens.css`; Tailwind is used for
  layout only.
- Inter for UI, JetBrains Mono only for code, keys, IDs and data values —
  never for labels or eyebrows.
- Depth comes from layered surfaces (`.panel`/`.card` on the page, `.well`
  and `.panel-inset` inside), 1px alpha borders (`--border`) and the
  two-stop shadows; no chart libraries; icons are the inline set in
  `src/lib/components/Icon.svelte`.
- Controls are the global classes in `app.css`: `.btn` (+ `-primary`,
  `-ghost`, `-danger`, `-sm`, `-lg`), `.input`, `.switch` and the drawn
  radios/checkboxes, `.tabs`/`.tab`, `.seg`/`.seg-btn`, `.badge`, `.chip`,
  `.tag`, `table.data`.
- Monitor mode renders with dashed borders and "would have" labels.
- Every destructive or enforcing change shows a one-line plain-language summary
  (`ConfirmLine`, or the policy diff preview from `src/lib/utils/diff.ts`)
  before it commits.
