# End-to-end browser tests

Playwright (bundled Chromium only) against a real control plane and the built
dashboard. No Docker, no network services: SQLite, FakeStripe, the console
emailer, in-memory rate-limit counters, no ClickHouse.

**Why `tests/e2e/` and not `apps/dashboard/e2e/`:** the suite drives two apps
(it starts and seeds `apps/control`, builds and serves `apps/dashboard`) and is
meant to grow into the sim lab, so it lives outside both as its own pnpm
workspace package (`e2e`). `@playwright/test` stays out of the dashboard's
dependencies, and the dashboard's `pnpm test` (vitest) is unaffected.

## Run

```sh
pnpm install                                       # repo root
(cd apps/control && uv sync)
pnpm --filter e2e browsers                         # once: Chromium headless shell into ~/Library/Caches/ms-playwright (Linux: ~/.cache/ms-playwright)
pnpm --filter e2e e2e                              # build + run everything (~40 s)
pnpm --filter e2e e2e specs/billing.spec.ts        # one file
pnpm --filter e2e e2e -g "next="                   # by title
E2E_SKIP_BUILD=1 pnpm --filter e2e e2e             # reuse apps/dashboard/build
```

What the config starts (`playwright.config.ts`, `webServer`), and stops again
afterwards:

| Server                                    | Port (`E2E_PORT_BASE`=18600) | Notes                                                                                                                                                                                                 |
| ----------------------------------------- | ---------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| control plane                             | 18611                        | fresh SQLite file in a temp dir, `alembic upgrade head`, `python -m fencepost_control.seed`, uvicorn, `FENCEPOST_ENVIRONMENT=test`, CORS + dashboard URL = 18601                                      |
| dashboard (`support/serve-dashboard.mjs`) | 18601, 18603                 | one `vite build`, served as a static SPA on two ports; each answers `/_app/env.js` with its own `PUBLIC_CONTROL_URL` (18611 / 18613, the latter with the two hosts), so one build serves both configs |
| control plane, two hosts                  | 18613                        | `FENCEPOST_DASHBOARD_URL=http://app.site.test:18603`, `FENCEPOST_SITE_URL=http://site.test:18603`, base URL `http://control.site.test:18613`                                                          |
| dashboard, two hosts                      | 18603                        | the same build; `/_app/env.js` adds `PUBLIC_SITE_URL` + `PUBLIC_APP_URL`                                                                                                                              |

The `split` project runs `specs/split.spec.ts` only (the `chromium` project
skips it): website and product on two hosts in the production shape —
`site.test`, `app.site.test` and `control.site.test`, one registrable domain
like `fencepost.dev`, mapped to 127.0.0.1 by Chromium's
`--host-resolver-rules`. `pnpm --filter e2e e2e --project split` runs it alone.

Server output goes to `tests/e2e/.logs/{control,split}.log`. The temp dir (SQLite
files, email outbox) is deleted at the end unless `E2E_KEEP=1`. Rate limits stay
on except the per-IP sign-in limit (every test signs in from 127.0.0.1). The
secret key and internal token are e2e-specific, not the shipped dev values.

## Debug

```sh
pnpm --filter e2e exec playwright install chromium   # headed/UI mode needs the full Chromium, not only the headless shell
pnpm --filter e2e e2e:ui                             # UI mode: watch, time-travel through each step
pnpm --filter e2e e2e --headed --workers 1 -g "MFA"
pnpm --filter e2e e2e --debug -g "invite"            # Playwright inspector, step by step
pnpm --filter e2e exec playwright show-trace test-results/<test>/trace.zip
```

Failed tests keep a trace and a screenshot in `test-results/`
(`trace: 'retain-on-failure'`); CI also writes the HTML report
(`playwright-report/`, `pnpm --filter e2e e2e:report`) and uploads it with the
traces and server logs as the `e2e-report` artifact, only when the job fails.
Delete `test-results/` and `playwright-report/` when done; they are gitignored.

## Landing-page tour screenshots

`support/tour-shots.mjs` takes the dashboard screenshots the landing page's
product tour shows (`apps/dashboard/static/tour`): the sim lab's Demo Site at
1440×900, light and dark, cropped per screen and written as WebP (`cwebp` on
PATH). It needs the lab running (without a Resend key, so the dev-only
sign-in link appears) and signs in as the lab org's owner, the first address
of `FENCEPOST_ADMIN_EMAILS` in `apps/control/.env` when the lab was seeded.
Mind the magic-link limit (5 per e-mail per 15 minutes):

```sh
cd tests/e2e && FP_TOUR_EMAIL=you@example.com node support/tour-shots.mjs   # → static/tour
```

## Conventions

- Every test makes its own user and org (`uniqueEmail`), so tests run in
  parallel (`fullyParallel`, 4 workers locally, 3 in CI) against the shared
  servers. `Api.signUp`/`account` mark the first-login tour as seen
  (`POST /auth/tour`) unless `{ tour: true }`, so the overlay never sits on
  top of a spec that is not about it.
- UI paths are covered once; elsewhere setup goes through `support/api.ts`
  (`new Api(page.request)` signs the page in through the same cookie jar,
  `new Api(request)` is a separate client).
- Selectors are roles, labels and accessible names, never CSS classes. The
  browser locale is forced to `en-US` so the English names stay valid once the
  UI is translated.
- Waiting: assert on what the server answered (a status line, a row, the
  URL), or wait for the response, before reloading.

## How the hard parts are done

- **Sign-in links**: `FENCEPOST_ENVIRONMENT=test` without a Resend key returns
  `dev_link`; the UI's dev-only "Open sign-in link" button opens it. An
  **expired** link is minted by `support/mint_expired_link.py`, which calls the
  control plane's own `issue_link_token` with the signer clock an hour back
  (test tooling, run with the e2e secret key; nothing in the app changed).
- **"Waiting for the first event"**: `sdkCheckIn` makes the call decide makes
  when an SDK fetches its license: `GET /internal/v1/entitlements` with
  `X-Internal-Token` and `X-Fencepost-Key: <site key>`. That stamps
  `api_keys.last_seen_at`, which `/api/v1/sdk/status` (the wizard's poll and the
  Install screen) reads.
- **Invite links**: the console emailer saves every email's HTML in
  `FENCEPOST_EMAIL_OUTBOX_DIR` (`<temp>/outbox/<server>/`); `support/outbox.ts`
  finds the invite by the invitee's address and takes the `/invite/<token>`
  link from it. No test-only endpoint exists in the product.
- **TOTP**: enrolment goes through the API (`/auth/mfa/enroll` + `activate`;
  Settings has no enrolment screen yet), codes come from `support/totp.ts`
  (RFC 6238).
- **Fired webhook alerts**: `support/fire_webhook_alert.py` queues a spike
  alert for one webhook destination through the control plane's own
  `deliver_notice` against the suite's database; the running control plane's
  queue worker (polling every 0.5 s here) sends it to the spec's local
  receiver, which answers 503/410/204 per path.
- **Billing**: FakeStripe's hosted Checkout/portal pages in the dashboard, with
  the Stripe test cards (4242 succeeds, 0002 declines, 3155 asks for 3-D Secure,
  0341 attaches but every charge fails; Checkout charges at once, so 0341 is put
  on through the portal before "Simulate renewal").

## Covered

| Spec                   | What                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `tour.spec.ts`         | first-login tour: opens for a new account, walks every step (the tour navigates, Next keeps focus, Back, Enter, a reload mid-tour resumes), Done is recorded server-side and the tour stays away after a reload with cleared storage; Escape dismisses (also recorded), replay from the help row is not recorded; a Checkout return shows its banner first and the tour starts on the next page                                                                                                                                                                                                                                                                                           |
| `onboarding.spec.ts`   | after sign-up step 2 (API) the shell sends a user without a site to setup; the wizard starts at the site, prefilled from the company website (EU region), key shown once and gone after reload, install snippets → SDK check-in turns "first event" green → plan step shows the Growth trial, nothing to pay → Overview                                                                                                                                                                                                                                                                                                                                                                   |
| `registration.spec.ts` | the full two-step registration through the UI: account (inline errors, throwaway address, newsletter) → check-your-inbox (cooldown) → dev link → company (website preview, searchable country, VAT format per country, US hides VAT and moves the region, role/size/goals) → setup → plan; "wrong email? change it"; keyboard country select in German; an account without a company is held on step 2                                                                                                                                                                                                                                                                                    |
| `plan-flow.spec.ts`    | pricing → Starter → `/signup?plan=starter` (price hint) → dev link in a cleared browser → company step (`?plan=starter` kept) → wizard → plan step (Starter preselected, select persists across a reload, compare link) → Checkout "← Back" returns to the step → 0002 declined, retry with 4242 → Billing "Starter is now active" + paid invoice + link to Overview; signed-in owner → "Choose Growth" → Checkout, cancel keeps Growth selected with "Try again"; a member at `/billing?checkout=agency` is told only an owner can buy                                                                                                                                                   |
| `auth.spec.ts`         | guard → `/login?next=`; sign-in lands on `next`; `//evil.example`, `https://evil.example/x`, `/\evil.example` stay on the origin (client and server); used, expired, invalid links; logout ends the session server-side (old cookie → 401); CSRF: no token / wrong token / foreign Origin → 403, valid → 201                                                                                                                                                                                                                                                                                                                                                                              |
| `mfa.spec.ts`          | the link stops at the code step (no session yet), wrong code error, TOTP gets in, a recovery code works once; enrolment from Settings (QR + manual key, wrong then right code, ten recovery codes once, turned off with a recovery code)                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `billing.spec.ts`      | upgrade with 4242 (banner, plan, paid invoice, banner gone after reload); 0002 decline + cancelled return; 3155 3-D Secure; portal downgrade, cancel at period end + banner, resume; dunning: 0341 renewal → payment-failed banner → 4242 retries → cleared                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `account.spec.ts`      | Settings → your account: profile inline validation, unsaved state, saved after a reload (browser time zone stored); email change (same address refused, link from the outbox opened signed out in another browser, used twice, notice to the old address); a second session listed with its network and signed out, then "all other sessions"; per-kind notification switch kept after a reload, the master switch, `/unsubscribe` links to the settings; German and a time zone from Language and region; data export download; delete account blocked as last owner → make a member owner → typed email → `/login?deleted=1`; a sole-member org deleted with the account after the tick |
| `settings.spec.ts`     | invite → outbox link → second browser signs up from the link and accepts → role change → last-owner protection (UI and 409); token shown once, works as Bearer, revoked → 401; site rename; delete with typed confirmation                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `alerts.spec.ts`       | rule create / pause / resume / delete; Slack destination on another host refused; email test send ends in the console emailer (outbox), with the console note                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `app.spec.ts`          | product screens without a session go to sign-in (no data call first, no mock); `/auth/config` has no open mode; signed in without ClickHouse the stats API says `demo: true` and the Overview shows the "Example data" note                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `a11y.spec.ts`         | axe-core WCAG 2.2 AA (`wcag2a/aa`, `wcag21a/aa`, `wcag22aa`) on every marketing, auth, docs and product route, light + dark × English + German (UI language via the `fencepost-locale` key, browser locale stays en-US); invite, public report and FakeStripe pages from real objects; the Settings account area open (pending email change, inline error, delete flow with the ownership transfer, a toast), `/email-change`; user menu, traffic drawer, policy tabs, chart tables, skip link, legal `?lang=`, the tour (spotlight step and closing card, Tab stays inside, Escape restores focus)                                                                                       |
| `marketing.spec.ts`    | landing, pricing, crawlers, docs, the three legal pages (UI language and `?lang=de`), status, every footer link: renders an h1, no console errors; pricing CTA; `/r/<token>?view=1` drops the marker                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |

## Not covered

- **decide / the Go hot path and real SDK traffic**: no decision API runs; the
  SDK check-in is simulated with decide's entitlements call. Verdicts, policy
  propagation and events are covered by the Go/SDK unit tests and the sim lab.
- **ClickHouse**: every stats endpoint serves its demo payload; the suite only
  asserts that this is marked as such. Real numbers need the sim lab.
- **Real Stripe**: only FakeStripe (same webhook path, no network).
- **Real email**: nothing is sent; the console emailer's outbox is read.
- GitHub OAuth (needs GitHub), Slack delivery to a real webhook, the scheduler
  jobs (digest, low-confidence, anomaly), Redis-backed rate limits, Postgres
  (SQLite only), and screens without a write flow (Traffic, Bots, Policies,
  Blocked, Visibility, Portfolio) beyond the Overview.
