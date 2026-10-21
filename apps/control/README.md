# Fencepost Control Plane

FastAPI service that manages everything around the Go decision API: orgs, users,
sites, API keys, policies, allowlists, the bot-family catalog, usage, events,
alerts and Stripe billing. It also serves the internal API the decision API
calls for entitlements, compiled policies and usage ingestion.

## Run it

Requires [uv](https://docs.astral.sh/uv/) (Python 3.12 is fetched automatically).

```bash
cd apps/control
uv sync
export FENCEPOST_ENVIRONMENT=dev             # or FENCEPOST_ENVIRONMENT=dev in apps/control/.env
uv run python -m fencepost_control.seed      # bot catalog + demo org/user/site/key
uv run uvicorn fencepost_control.main:app --reload --port 8000
```

The environment defaults to `production` (fail closed): without `FENCEPOST_ENVIRONMENT=dev`
(or `test`) the app refuses the shipped dev secrets, needs a metrics token and a billing
configuration, sends Secure cookies only and never puts sign-in links into API responses.
`pnpm dev:split`, the sim lab, the e2e suite and pytest opt in to `dev`/`test` themselves.

- Health: `GET http://localhost:8000/healthz`
- OpenAPI docs: `http://localhost:8000/docs` (dev/test only)
- Sign in: `POST /auth/magic-link {"email": "you@example.com"}` — emails are never
  sent in dev (the link is logged to the console), and in `dev`/`test` the JSON
  response also carries it as `dev_link`, so the dashboard can offer an "open
  link" button. Open it to get a session cookie.
- Demo internal call:
  `curl -H 'X-Internal-Token: dev-internal-token' -H 'X-Fencepost-Key: fp_test_dev' localhost:8000/internal/v1/entitlements`

### Tests & lint

```bash
uv run pytest
uv run ruff check .
```

### Database

Default is SQLite (`sqlite+aiosqlite:///./dev.db`); tables are auto-created at
startup in dev. For Postgres (docker-compose service in `infra/`):

```bash
export FENCEPOST_DATABASE_URL=postgresql+psycopg://fencepost:fencepost@localhost:5432/fencepost
uv run alembic upgrade head
```

Migrations live in `migrations/` (one initial revision). `alembic` reads
`FENCEPOST_DATABASE_URL` and converts the async driver suffix automatically.

## Configuration

All settings are pydantic-settings, env-prefixed `FENCEPOST_` (a local `.env` is read too):

| Variable | Default | Purpose |
| --- | --- | --- |
| `FENCEPOST_DATABASE_URL` | `sqlite+aiosqlite:///./dev.db` | SQLAlchemy async URL |
| `FENCEPOST_SECRET_KEY` | `dev-secret-change-me` | signs sessions + magic links |
| `FENCEPOST_INTERNAL_TOKEN` | `dev-internal-token` | `X-Internal-Token` for `/internal/v1/*` (compared in constant time) |
| `FENCEPOST_ENVIRONMENT` | `production` | `dev`/`test` must be set explicitly. Anything else refuses to start while `FENCEPOST_SECRET_KEY` or `FENCEPOST_INTERNAL_TOKEN` is empty or at its dev default, while metrics are on without `FENCEPOST_METRICS_TOKEN`, or without a billing setup (below); it also makes the auth cookies `Secure` with a `__Host-` name prefix (needs https), turns off `/docs`, `/redoc`, `/openapi.json`, `dev_link` and FakeStripe's hosted pages and webhooks |
| `FENCEPOST_SESSION_MAX_AGE` | `1209600` (14 days) | lifetime of a server-side session (`user_sessions.expires_at`) |
| `FENCEPOST_MGMT_TOKEN_DEFAULT_DAYS` | `90` | lifetime of a management token created without an explicit expiry |
| `FENCEPOST_REDIS_URL` | `""` | Redis for rate-limit counters shared across replicas; empty (or Redis erroring) → per-process memory counters |
| `FENCEPOST_RATE_LIMIT_ENABLED` | `true` | master switch for the limits below |
| `FENCEPOST_RATE_LIMIT_LOGIN_PER_IP` | `30` | sign-in steps (magic link, sign-up, verify, callback, GitHub, MFA verify) per client IP per 10 minutes |
| `FENCEPOST_RATE_LIMIT_LOGIN_PER_EMAIL` | `5` | magic links / sign-up mails per address per 15 minutes |
| `FENCEPOST_RATE_LIMIT_API_PER_MINUTE` | `600` | `/api/v1` + `/auth` requests per session or per management token per minute |
| `FENCEPOST_RATE_LIMIT_RADAR_PER_IP` | `20` | Scraper Radar scans (`GET /public/radar`) per client IP per 10 minutes; cached answers do not count |
| `FENCEPOST_RATE_LIMIT_INQUIRY_PER_IP` | `5` | agency inquiries (`POST /public/agency-inquiry`) per client IP per hour |
| `FENCEPOST_AGENCY_INQUIRY_TO` | `""` | where the website's agency form is delivered (console emailer until sending is on); empty → `FENCEPOST_COMPANY_EMAIL` |
| `FENCEPOST_TRUSTED_PROXY_HOPS` | `0` | proxies in front of the control plane that append to `X-Forwarded-For`; `0` = use the socket address (never trust the header) |
| `FENCEPOST_BASE_URL` | `http://localhost:8000` | used in magic links / OAuth redirects |
| `FENCEPOST_DASHBOARD_URL` | `http://localhost:5173` | the product's origin (`app.<domain>`): post-login redirect, sign-in and invite links, Checkout/portal returns, email buttons; a CORS + CSRF origin |
| `FENCEPOST_RESEND_API_KEY` | unset | unset → ConsoleEmailer (logs, dev-only sign-in button; outside dev/test it logs recipient and subject only); set → Resend for every email (see "Sending email with Resend") |
| `FENCEPOST_CONSOLE_EMAILER_UNSAFE` | `false` | outside dev/test without Resend: log whole messages (sign-in links included) and save the outbox, for a first-account bootstrap only — whoever reads the logs can sign in as anyone |
| `FENCEPOST_EMAIL_FROM` | `""` | sender of sign-in links, invites and billing mail (`Fencepost <login@mail.example.com>`, a domain verified in Resend); **required** once the key is set (the app refuses to start without it) |
| `FENCEPOST_ALERT_FROM` | `""` | sender of notifications (alerts, low-confidence, digest). Notifications stay on the console until **both** `FENCEPOST_RESEND_API_KEY` and `FENCEPOST_ALERT_FROM` are set |
| `FENCEPOST_EMAIL_REPLY_TO` | `""` | optional `Reply-To` on every message |
| `FENCEPOST_RESEND_API_URL` / `FENCEPOST_EMAIL_TIMEOUT_SECONDS` / `FENCEPOST_EMAIL_MAX_ATTEMPTS` | `https://api.resend.com` / `10` / `3` | Resend endpoint, per-request timeout, attempts on 429/5xx/transport errors |
| `FENCEPOST_ADMIN_EMAILS` | `""` | comma-separated addresses that get `users.is_admin` on sign-in, on account creation and in the seed (only granted, never revoked by this list); lives in the operator's `.env` only |
| `FENCEPOST_BLOCK_DISPOSABLE_EMAILS` | `true` | refuse sign-ups and sign-in links for throwaway-mail domains (a small built-in list, `services/signup.py`) |
| `FENCEPOST_ENV_FILE` | `.env` | the dotenv file read at start (relative to the working directory); empty = none (the test suites) |
| `FENCEPOST_LOWCONF_MIN` | `50` | unsure-band (score 20–60) events per family×route per hour on enforced traffic before a low-confidence email is composed |
| `FENCEPOST_DIGEST_WEEKDAY` | `monday` | Weekday the "Your week in bots" digest goes out (English day name, case-insensitive). Empty string disables the digest |
| `FENCEPOST_EMAIL_OUTBOX_DIR` | `""` | Where the console emailer saves each email's HTML part (path is logged). Empty = `<temp dir>/fencepost-emails` |
| `FENCEPOST_COMPANY_NAME`, `_LEGAL_FORM`, `_ADDRESS`, `_REGISTER`, `_VAT_ID`, `_EMAIL` | `[placeholders]` | Impressum data in every email footer; the company profile edited in the admin panel wins field by field |
| `FENCEPOST_ADMIN_URL` | `""` | the admin panel's origin (`admin.<domain>`): admin sign-in links, a CORS + CSRF origin. Empty = `/admin` on `FENCEPOST_DASHBOARD_URL` |
| `FENCEPOST_ADMIN_EMAILS` | `""` | comma-separated admin addresses (owner's `.env` / Coolify only, never the repo); with `users.is_admin` the admins of the admin panel |
| `FENCEPOST_ADMIN_SESSION_MAX_AGE` | `28800` (8 h) | how long a TOTP check on a session opens the admin API |
| `FENCEPOST_BROADCAST_WORKER` | `true` | run legal-update broadcasts in-process (and resume them at startup) |
| `FENCEPOST_BROADCAST_PER_SECOND` / `_BATCH_SIZE` | `2.0` / `50` | broadcast pace (Resend's default limit is 2 requests/s) and batch size |
| `FENCEPOST_DECIDE_URL` | `""` | decide's base URL for the admin panel's health check (`/healthz`); empty = shown as not measurable |
| `FENCEPOST_SITE_URL` | `""` | the website's origin (`<domain>`): Impressum/privacy links in emails and public report share URLs (`/r/<token>`); a CORS + CSRF origin. Empty = `FENCEPOST_DASHBOARD_URL` (one origin for both) |
| `FENCEPOST_METRICS_ENABLED` | `1` | Serve the Prometheus-compatible `GET /metrics` endpoint |
| `FENCEPOST_METRICS_TOKEN` | `""` | `/metrics` requires `Authorization: Bearer <token>` (constant-time compare). **Required outside dev/test** while metrics are enabled (else the app refuses to start; `/metrics` lists every tenant's sites); unset in dev/test means open |
| `FENCEPOST_OTEL_ENDPOINT` | `""` | OTLP/HTTP collector base URL (e.g. `http://jaeger:4318`). Empty = tracing never initialises and the OpenTelemetry packages are not even imported |
| `FENCEPOST_OTEL_SAMPLE_RATIO` | `1.0` | Trace sampling ratio when tracing is on |
| `FENCEPOST_GITHUB_CLIENT_ID/SECRET` | unset | unset → `/auth/github` returns 503 |
| `FENCEPOST_STRIPE_SECRET_KEY` | unset | unset → FakeStripe (offline dev/tests, fake hosted Checkout/Portal). Outside dev/test either this **and** the webhook secret, or `FENCEPOST_BILLING_OFFLINE=1`; otherwise the app refuses to start |
| `FENCEPOST_STRIPE_WEBHOOK_SECRET` | unset | webhook signature verification; required with a key outside `dev`/`test` |
| `FENCEPOST_BILLING_OFFLINE` | `false` | outside dev/test: run without payments on FakeStripe — nobody can buy a plan (plans change in the admin panel), `POST /webhooks/stripe` refuses every event. The startup log names the billing mode |
| `FENCEPOST_STRIPE_AUTOMATIC_TAX` | `false` | live only: let Stripe Tax compute VAT in Checkout |
| `FENCEPOST_CLICKHOUSE_URL` | unset | ClickHouse HTTP URL (e.g. `http://fencepost:fencepost@clickhouse:8123/?database=fencepost`); unset → events + dashboard stats return demo data |
| `FENCEPOST_CLICKHOUSE_URL_EU` / `FENCEPOST_CLICKHOUSE_URL_US` | unset | Per-data-region ClickHouse. `_EU` overrides `FENCEPOST_CLICKHOUSE_URL` (which is the eu store); `_US` enables the us region. Each site is read only from its own region's store (`Site.data_region`); a region without a store serves demo data, never another region's. Multi-site views (portfolio, benchmarks, client reports) query each region for its own sites and merge in Python. See `services/regions.py` for when a site's region may change |
| `FENCEPOST_SEED_MGMT_TOKEN` | empty | with the demo seed only (dev/test by default, `--demo`): `python -m fencepost_control.seed` also creates a management token for the demo org with this secret (`fpm_…`, 20+ chars, hashed at rest, never expires), for the sim lab's install testbed |
| `FENCEPOST_WEBHOOK_ALLOW_PRIVATE` | `false` | **test fixture only**: webhook destinations may use http:// and private/loopback targets (the e2e receiver); refused outside `dev`/`test` |
| `FENCEPOST_WEBHOOK_WORKER` | `true` | run the alert-webhook queue worker in this process (safe on every replica) |
| `FENCEPOST_WEBHOOK_QUEUE_INTERVAL` | `5.0` | seconds between queue polls when it is idle |
| `FENCEPOST_OPEN_DASHBOARD` | `false` | **test fixture only**: the dashboard-compat API without a session (the pytest suites use it to exercise those endpoints); refused outside `dev`/`test`, set by no lab or deployment |
| `FENCEPOST_CORS_ORIGINS` | `""` | comma-separated extra CORS origins (credentials allowed), in addition to `FENCEPOST_DASHBOARD_URL`, `FENCEPOST_SITE_URL` and `FENCEPOST_ADMIN_URL` |
| `FENCEPOST_ENABLE_SCHEDULER` | `false` | run the daily job as an asyncio loop |
| `FENCEPOST_AUTO_CREATE_DB` | `true` | create tables at startup (use alembic in prod) |
| `FENCEPOST_TABLES_S3_BUCKET` | `""` | switches on the [table publisher](#table-publisher-multiple-pops); empty = off (decide reads bots.json from disk and pulls policies per site) |
| `FENCEPOST_TABLES_S3_ENDPOINT` / `_REGION` / `_ACCESS_KEY` / `_SECRET_KEY` | `""` / `us-east-1` | the S3-compatible store (write credentials) |
| `FENCEPOST_TABLES_S3_PREFIX` / `_PATH_STYLE` | `fencepost/tables/` / `true` | key prefix; `false` = virtual-host addressing |
| `FENCEPOST_TABLES_SIGNING_KEY` | `""` | base64 Ed25519 seed the manifest is signed with (`fencepost-control tables keygen`); required outside `dev`/`test` |
| `FENCEPOST_TABLES_CHANNEL` | `fencepost:tables` | Redis channel (on `FENCEPOST_REDIS_URL`) announcing each bundle |
| `FENCEPOST_TABLES_PUBLISH_INTERVAL` | `300` | seconds between periodic publishes (unchanged content is skipped); `0` = only on changes and from the CLI |

## Emails

Every email is rendered from Jinja2 templates in
`src/fencepost_control/emails/templates/`, once per language: `en/` and `de/`
hold each email's plain-text part (`<name>.txt`, whose `subject` and
`preheader` blocks are the subject and the inbox preview line), its HTML part
(`<name>.html`) and the language's footer (`_layout.*`); the table-based base
layout (inline styles in the dashboard's tokens, a `prefers-color-scheme:
dark` block) and the macros are shared at the top level. German uses the
formal "Sie", like the dashboard. Dates, numbers, percentages and money are
formatted per language (`emails/fmt.py`: `12 Oct 2026` · `€79.00` ·
`59.7%` / `12.10.2026` · `79,00 €` · `59,7 %`).

**Which language.** The recipient's `users.locale` (set from the dashboard's
language switch or Settings, `PATCH /auth/me {locale}`, and from the language
an account signed up in), else the `locale` the dashboard sent with the
sign-in, sign-up or invite request, else `Accept-Language`, else English
(`services/locale.py`). Owner emails (billing, digest, scans) use the owner's
language; an alert to an address without an account uses the org owner's.
The legal-update broadcast uses each recipient's language with the matching
document; a recipient without a stored language gets German first, then
English. The footer carries the Impressum data from
`FENCEPOST_COMPANY_*`; notification emails (digest, alerts, low-confidence,
anomaly, content theft) also link to Settings → Notifications
(`/settings#notifications`).

| Template | Sent by |
| --- | --- |
| `magic_link`, `signup_confirmation` | `POST /auth/magic-link`, `POST /auth/signup` (sign-up wording when opening the link creates the account) |
| `member_invite` | `POST /api/v1/orgs/{id}/members` |
| `alert` (`new_family`, `spike`, `block_rate`) | `services/alerts.py`, per email destination of a rule |
| `low_confidence`, `anomaly`, `content_theft`, `weekly_digest` | the hourly/weekly jobs |
| `payment_failed`, `invoice_paid` | Stripe webhook (`invoice.payment_failed`, `invoice.paid`; a paid invoice also ends a grace period and reactivates suspended sites) |
| `trial_ending` | the daily job, once per trial, 3 days before it ends (marked in the audit log); skipped when the owner turned it off |
| `email_change_verify`, `email_change_notice`, `email_change_taken` | `POST /auth/email-change` (to the new address) and its confirmation (to the old one) |

Nothing is sent by default: without `FENCEPOST_RESEND_API_KEY` (and, for
alerts, `FENCEPOST_ALERT_FROM`) the console emailer logs subject + text and
saves the HTML part to `FENCEPOST_EMAIL_OUTBOX_DIR`, logging the file path.

### Sending email with Resend

Settings live in `apps/control/.env` (git-ignored; copy
[`.env.example`](.env.example), which lists every variable). `uv run …`
from `apps/control`, `pnpm dev:split` and the sim lab (`env_file` in
`sim/docker-compose.yml`) read it; production sets the same variables in
Coolify. The test suites never read it (`FENCEPOST_ENV_FILE=`).

```dotenv
FENCEPOST_RESEND_API_KEY=re_…
FENCEPOST_EMAIL_FROM=Fencepost <login@mail.example.com>
FENCEPOST_ALERT_FROM=Fencepost alerts <alerts@mail.example.com>
FENCEPOST_EMAIL_REPLY_TO=support@example.com   # optional
```

Then send one real message to check key, sender domain and DNS:

```bash
cd apps/control
uv run fencepost-control emails send-test you@example.com                  # sign-in sender
uv run fencepost-control emails send-test you@example.com --notifications  # alert sender
```

Exit code 0 = Resend accepted it; 1 = Resend refused it (the reason is
printed, e.g. an unverified domain); 3 = no key/sender configured, the message
was only logged. How the client behaves (`services/emailer.py`): Resend's
HTTP API with a 10 s timeout, one `Idempotency-Key` per message reused across
retries, up to 3 attempts on 429/5xx/transport errors with exponential
backoff (`Retry-After` honoured), errors logged with Resend's message but
never the key, text + HTML parts from the templates. A failed sign-in email
is a 502 `{"code": "email_failed"}`, not a silent success. Notifications
carry `List-Unsubscribe: <{BASE_URL}/email/unsubscribe?token=…>` and
`List-Unsubscribe-Post: List-Unsubscribe=One-Click` (RFC 8058); the POST adds
the address to `email_suppressions`, which the notification sender checks
together with the per-kind preferences; Settings → Notifications turns them
back on. Transactional mail (sign-in,
invites, billing) never carries those headers. With a key set, the
dashboard's dev-only "open sign-in link" button disappears in every
environment (`dev_links_enabled`).

Preview every template with sample data (nothing is sent):

```bash
uv run fencepost-control emails list
uv run fencepost-control emails preview all --out /tmp/fencepost-email-previews   # both languages + index.html
uv run fencepost-control emails preview magic_link --locale de                    # one language
uv run fencepost-control emails preview weekly_digest --env   # with your FENCEPOST_* settings
```

`tests/test_email_templates.py` snapshots subject + text of each template in
each language (`tests/snapshots/emails/<locale>/`; regenerate with
`UPDATE_SNAPSHOTS=1`), checks the HTML is well-formed, fails when a template
or partial exists in one language only, and flags English words in a German
email.

**Error codes.** Every user-facing refusal keeps its English `detail` and gets
a stable `code` (+ `params` for the `{placeholders}`) next to it, added by one
exception handler from the registry in `src/fencepost_control/errors.py`;
request validation answers `code: "invalid_field"`. `tests/test_error_codes.py`
fails when a new literal refusal has no code and keeps
`apps/dashboard/src/lib/i18n/server-codes.json` current (`UPDATE_SNAPSHOTS=1`).

## API overview

Auth (`/auth/*`, JSON POSTs): `GET /auth/config`, `POST /auth/magic-link
{email, next?, locale?}`, `POST /auth/signup {email, first_name, last_name, accept_terms,
marketing_opt_in?, next?, plan?, locale?}` (step 1), `POST /auth/signup/company {company_name,
website, country, vat_id?, job_role, company_size, primary_goals[], heard_about?,
plan?, first_name?, last_name?, accept_terms?, marketing_opt_in?}` (step 2),
`PATCH /auth/profile {first_name?, last_name?, job_role?, heard_about?,
marketing_opt_in?, notification_emails?, timezone?}`, `POST /email/unsubscribe {token}`,
`POST /auth/verify {token}`, `POST /auth/verify/preview {token}`, `GET /auth/callback?token=`
(redirect only), `GET /auth/github?next=` (+callback), `POST /auth/logout`, `POST /auth/logout-all`, `GET /auth/sessions`,
`DELETE /auth/sessions/{id}`, `POST /auth/sessions/revoke-others`, `GET /auth/csrf`,
`GET /auth/me` (with `locale`), `PATCH /auth/me {locale: "en"|"de"|null}` (the
language of app and emails; null = follow the browser), the account endpoints of Settings (below, "The user's own
account"),
`POST /auth/tour {state: done|dismissed}` (the dashboard's first-login tour
ended; sets `users.tour_completed_at`, which `/auth/me` returns as
`tour_completed_at` so the tour runs once per account; sessions only, a
management token gets 403), and the TOTP endpoints under `/auth/mfa` (below).

- Sign-in links point at the dashboard's `/login/verify?token=…`, which redeems
  them with `POST /auth/verify` (sets the cookie, returns `{ok, next, created}`).
  A link works **once** (its nonce is stored in `magic_link_redemptions`) and for
  15 minutes; failures are 400 with `detail.code` = `expired` | `used` |
  `invalid`. Nothing redeems a link on a GET: `GET /auth/callback?token=`
  (older links, scripts) only redirects to `/login/verify?token=…`.
  **Login CSRF:** `/login/verify` first calls `POST /auth/verify/preview`
  (`{email, signup}`, nothing used up) and redeems at once only when this
  browser asked for a link to that address (the dashboard remembers the
  request for 20 minutes, `lib/auth/requested-link.ts`); otherwise it shows
  "Sign in with this link? … as {email}" and waits for a click.
- **Two-step sign-up** (`services/accounts.py`, `services/signup.py`).
  Step 1 `POST /auth/signup` creates nothing: the signed link carries the
  names, the consent (time, IP prefix, UA hash) and the newsletter choice.
  Opening it creates the **user only** (`email_verified_at` set, one
  `legal_consents` row per document with `source='signup'`, the version from
  `services/legal.current_version()`), and `next` becomes
  `/signup/company?…`. Step 2 `POST /auth/signup/company` (session, no org
  yet, else 409) validates the company fields and creates the org with the
  14-day growth trial; the org's data region (default for new sites) follows
  the country (`suggested_region`). Until then `/auth/me` says
  `needs_company: true`. A sign-in link or GitHub for an unknown address also
  creates a user without consent rows (`consent_missing: true`); step 2 then
  requires the names and `accept_terms` too. An invitee (`next=/invite/…`)
  skips step 2 and accepts the terms on `POST /invites/{token}/accept
  {accept_terms}`. Signing up with a known address only emails a sign-in
  link; the response is identical.
- **Validation** (all 422 with `detail = {code, field, message}`): emails are
  trimmed, lower-cased and their domain IDNA-encoded; throwaway domains are
  refused (`disposable_email`, `FENCEPOST_BLOCK_DISPOSABLE_EMAILS`); `website`
  becomes a bare domain; `country` is ISO 3166-1 alpha-2; `vat_id` is checked
  against the country's format only (EU per VIES formats with Greece as `EL`,
  plus GB/CH/NO; VIES is never called), the prefix may be left out; `job_role`,
  `company_size` and `primary_goals` come from fixed lists. Settings → Company
  edits go through `PATCH /orgs/{id}` with the same checks (a new country
  re-checks the stored VAT ID).
- **GitHub OAuth** carries a random `state` and a PKCE S256 challenge; state and
  verifier sit in the signed, HttpOnly `fp_gh_state` cookie (10 minutes) and
  the callback refuses a missing or different state (400 `github_state`)
  before any code exchange; the exchange sends `code_verifier` and the
  `redirect_uri` (URL-encoded in the authorize URL).
- **GitHub** from the sign-up page passes `accept_terms=1&marketing=0|1`;
  they travel in the signed `fp_gh_signup` cookie and a new account gets its
  consent rows with `source='github'` (names from the GitHub profile). From
  the login page there is no consent yet; step 2 asks.
- **Admins**: `FENCEPOST_ADMIN_EMAILS` → `users.is_admin` on sign-in, account
  creation and in the seed; `/auth/me` returns `is_admin`.
- `plan` (`free|starter|growth|agency`, the pricing-page button) travels inside
  the signed link, so it survives the link being opened in another browser:
  a new account's first org stores it as `orgs.intended_plan` (shown by the
  onboarding wizard's last step; `PATCH /orgs/{id} {intended_plan}` changes it,
  the billed `plan` only changes through Stripe), a known address's link lands
  on `/billing?checkout=<plan>` instead of `next`. Unknown plans are 422.
  Growth is the trial plan: a new org already runs it, so its checkout is
  deferred to the end of the trial (trial-ending email, "Keep Growth" in
  Billing); Starter and Agency are paid from day one.
- `dev_link` is included only when `FENCEPOST_ENVIRONMENT` is `dev` or `test`
  **and** `FENCEPOST_RESEND_API_KEY` is unset (`dev_links_enabled`); never in
  production or staging.
- `next`: only same-origin relative paths survive (`safe_next`: no `//host`,
  backslashes, control characters, absolute URLs or `/login`/`/signup` loops);
  anything else becomes `/overview`.
- `GET /auth/config` (public, no secrets): `{github, environment, dev_links,
  block_disposable_emails}`. `/auth/me` returns `name`, `first_name`,
  `last_name`, `job_role`, `heard_about`, `email_verified_at`,
  `marketing_opt_in` (+ `_at`), `notification_emails`, `is_admin`,
  `needs_company`, `consent_missing`, per org `sites` (count), `intended_plan`,
  `trial_ends_at`, `subscribed` (a live subscription: plan changes go through
  the portal), `region`, `country`, `vat_id`, `website`, `company_size`,
  `primary_goals`, plus `mfa_enabled`, `timezone`, `pending_email` and the
  session's `csrf_token`.

### The user's own account (`api/account.py`, Settings → your account)

Sessions only; a management token gets 403.

- **Profile**: `PATCH /auth/profile` (above). `timezone` is an IANA name
  checked against `zoneinfo` (the `tzdata` package ships it), `""` clears it;
  the dashboard stores the browser's zone on the first profile save and uses
  it for every date it formats. `marketing_opt_in_at` moves only when the
  choice changes.
- **Notification preferences**: `GET /auth/notifications` →
  `{all_enabled, kinds: {kind: bool}, groups, mandatory}`; `PUT
  /auth/notifications {all?, kinds?}`. Kinds (`models.NOTIFICATION_KINDS`):
  `new_family`, `spike`, `block_rate` (alert rules), `low_confidence`,
  `anomaly`, `content_theft` (the hourly scans), `weekly_digest`,
  `trial_ending`; anything else is 422 `unknown_kind`. No row = on.
  `all=false` is the same `email_suppressions` row the one-click
  `List-Unsubscribe` writes, so one-click still means all notifications.
  Enforced where mail is sent (`services/notify_prefs.allowed`):
  `NotificationEmailer` gets the `kind` from every caller (rule alerts, the
  scans, the digest; the daily job now sends rule alerts through it too) and
  skips the address; the trial reminder checks it in `services/jobs.py`.
  Addresses without an account (an alert destination such as a team inbox)
  only have the all-off switch. Sign-in links, security notices, invites,
  failed payments and paid invoices are always sent.
- **Email change** (`services/email_change.py`, `pending_email_changes`):
  `POST /auth/email-change {email, code?}` → 202 `{sent, email, expires_in: 900}`.
  **Re-authentication first:** with TOTP on, `code` (a current authenticator
  code; 403 `reauth_mfa` without, 400 when wrong); without TOTP, the session
  must be younger than 15 minutes (403 `reauth_required`; the dashboard then
  offers a sign-in link to the current address).
  The address is validated like sign-up (422 `same_email`,
  `disposable_email`, …) and rate limited per user (5 per hour) and per
  address (the sign-in limit). A free address gets a 15-minute, single-use
  link (`{FENCEPOST_DASHBOARD_URL}/email-change?token=…`, only sha256 stored);
  an address that already has an account gets an "email change was not
  possible" note instead and nothing is stored — the answer is the same, so
  the endpoint reveals no more than sign-in does. A new request or `DELETE
  /auth/email-change` cancels the open one. `POST /auth/email-change/confirm
  {token}` needs no session (the token proves the new inbox; CSRF treats it
  like a sign-in step): 400 `invalid` | `used` | `expired`, 409 `email_taken`
  when the address was taken meanwhile; otherwise `users.email` switches,
  `email_verified_at` is set, an all-off suppression moves along, every org
  of the user logs `user.email_changed`, and the old address gets a notice.
  Every other session of the account ends (`sessions.revoke_all`); the
  confirming browser keeps its session when it is the account's own.
- **Sessions**: `GET /auth/sessions` adds `ip_prefix` (the /24 or /48 the
  session was created from, `user_sessions.ip_prefix`) and `device` (`{browser,
  os}`; `user_agent` is that label as text — only `Chrome|macOS`-style labels
  are stored, never the raw User-Agent). Ended sessions are deleted 30 days
  after they expired or were revoked (daily job); `POST
  /auth/sessions/revoke-others` → `{revoked}` keeps the calling session.
- **Export**: `GET /auth/export` → a JSON attachment
  (`fencepost-account-export/1`): profile, legal consents, memberships,
  notification settings, a pending email change, sessions (no hashes) and up
  to 1000 audit rows the user made in orgs they belong to. Org data is the
  owner's org export.
- **Deletion preview**: `GET /auth/account/deletion` → `{blocking,
  deleted_with_account, kept, mfa_required}` (see `POST
  /api/v1/account/delete` under "Data deletion and export").

### Sessions, cookies, CSRF, rate limits

- **Server-side sessions.** Signing in stores a row in `user_sessions` (only the
  sha256 of the session secret); the cookie carries the signed secret. Every
  request checks that the session exists, is not revoked and has not expired,
  so `POST /auth/logout` invalidates a copied cookie at once and
  `POST /auth/logout-all` ends every session of the user. `GET /auth/sessions`
  lists the live ones (`current` marks this one), `DELETE /auth/sessions/{id}`
  ends one.
- **Cookies** (`Path=/`, no `Domain`, `SameSite=Lax`; with
  `FENCEPOST_ENVIRONMENT=production` also `Secure` and named with the `__Host-`
  prefix): `fp_session` (HttpOnly, the signed session id), `fp_csrf` (readable
  by JavaScript on purpose, the CSRF token), `fp_mfa` (HttpOnly, 5 minutes, the
  pending TOTP step), `fp_next` (HttpOnly, 10 minutes, the GitHub round trip's
  landing path). A dashboard on another origin must be on the same site (e.g.
  `app.example.com` + `api.example.com`) for `SameSite=Lax` cookies to be sent
  with its `credentials: 'include'` requests.
- **CSRF** is one global middleware (`middleware.py`), so endpoints added later
  are covered without opting in. Every `POST/PUT/PATCH/DELETE` carrying a
  session cookie must (1) come from a trusted origin when the browser names one
  (`Origin` ∈ `FENCEPOST_CORS_ORIGINS` + `FENCEPOST_DASHBOARD_URL` +
  `FENCEPOST_SITE_URL` + `FENCEPOST_BASE_URL`; without `Origin`, `Sec-Fetch-Site: cross-site` is
  refused) and (2) send `X-CSRF-Token` = HMAC(secret key, session secret). The
  SPA reads it from the `fp_csrf` cookie, or from `csrf_token` in `/auth/me`,
  `/auth/verify` and `/auth/mfa/verify` (or `GET /auth/csrf`) when it runs on
  another origin (`apps/dashboard/src/lib/api/csrf.ts`). Refusals are 403 with
  `{"code": "csrf"}`. Not checked: `Authorization: Bearer` management-token
  calls, requests without a session cookie, and endpoints with their own
  signature or secret (`/internal/*`, `/webhooks/stripe`, `/slack/interactions`,
  `/slack/action`, `/actions/low-confidence` (the signed token in the form),
  the dev/test-only `/fake-stripe/*`). The sign-in steps
  (`/auth/magic-link`, `/auth/signup`, `/auth/verify`, `/auth/mfa/verify`) get
  the origin check but no token, so a stale cookie never locks anyone out.
- **Rate limits** (`services/ratelimit.py`, fixed windows, Redis when
  `FENCEPOST_REDIS_URL` is set, else per-process memory): sign-in steps per IP,
  magic-link/sign-up/admin-link mails per address, second-factor attempts per
  user (5 per 5 minutes; 10 wrong codes in a day pause code sign-in until the
  day's window ends and email the account, `mfa_locked`), and the API per
  session or management token. Over the limit:
  `429` with `Retry-After` (seconds).
- **Management tokens** expire: `POST /api/v1/orgs/{id}/tokens` takes
  `expires_at` (a future ISO datetime, or `"never"`) **or** `expires_in_days`
  (1–3650); with neither the token lives `FENCEPOST_MGMT_TOKEN_DEFAULT_DAYS`
  (90). The dashboard's `POST /api/v1/org/tokens` keeps its
  `expiresInDays` 30/90/365 choices, `null` meaning never and an omitted field
  the 90-day default. Expiry is enforced on every request (401
  `Management token expired`); tokens created before expiry existed have
  `expires_at = null` and never expire. `last_used_at` is updated on every use.
  A token acts as `admin` for automation but never creates tokens or invites,
  promotes or removes people: 403 `humans_only` (management and dashboard
  API). Scopes are planned (TODO.md).
- **Security headers** (`middleware.SecurityHeadersMiddleware`): every
  response gets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`; HTML without its own policy a restrictive
  CSP (inline styles, forms to this origin, no framing); with an https
  `FENCEPOST_BASE_URL` also HSTS. Routes that set their own header keep it
  (the white-label report, `/r/<token>` with the boot script's hash).
- **Admin origin:** with `FENCEPOST_ADMIN_URL` set, `/admin/v1/*` and
  `/admin/auth/*` refuse any other `Origin` (403 `admin_origin`, reads
  included) and cross-site requests without one.
- **Access log:** `token`, `t`, `key`, `code` and `state` query values are
  redacted in uvicorn's access log.

### Public website endpoints (`api/public.py`)

No session, rate limited per client IP, CORS like everything else.

- `GET /public/radar?domain=<host>` — the website's **Scraper Radar**
  (`services/radar.py`): fetches the domain's `robots.txt` and `llms.txt` and
  evaluates the bot catalog (`packages/bots/bots.json`, `FENCEPOST_BOTS_FILE`
  in a container) against them: per family `allowed` / `blocked` / `partial`
  for the site root plus whether the family is named at all (otherwise the
  `*` group applies), the same for the verified search engines, and a
  summary. Nothing is measured — it only reads what the site publishes, and
  the dashboard says so. Fetch fencing against SSRF: the input must be a
  hostname (no IP literals, ports, paths or userinfo); it is resolved first
  and **every** address must be public (loopback, private, link-local,
  multicast, reserved, unspecified and IPv4-mapped equivalents → `400
  not_public`; no address → `422 unresolvable`); the connection is pinned to
  the checked address with the hostname as SNI and `Host`; redirects are
  followed by hand (3 hops, each re-checked, http(s) on default ports only);
  5 s per request, 256 KB per body, a deadline per scan; answers are cached
  per domain for 10 minutes (`cached: true`). File states: `ok`, `missing`
  (404/410), `not_text` (an HTML page), `too_large`, `unreachable`, `error`.
- `POST /public/agency-inquiry` `{email, company?, sites?, message?}` — the
  `/agencies` waitlist form. Trusted origins only (`403` otherwise). `202`; the message goes through the configured
  emailer to `FENCEPOST_AGENCY_INQUIRY_TO` (console emailer: logged, never
  sent). A filled hidden `website` field is a bot: `202`, nothing delivered.
  Nothing is stored.

### Two-factor authentication (TOTP)

`GET /auth/mfa` → `{enabled, pending, recovery_codes_remaining}`;
`POST /auth/mfa/enroll` → `{secret, otpauth_uri, qr_svg}` (an SVG `data:` URI);
`POST /auth/mfa/activate {code}` → `{enabled, recovery_codes}` (ten codes, shown
once, sha256 at rest; other sessions are ended); `POST /auth/mfa/recovery-codes
{code}` issues new ones; `POST /auth/mfa/disable {code}`. With TOTP on, no way
in creates a session directly: `POST /auth/verify` answers
`{ok, next, mfa_required: true}`, the GitHub callback redirects to `<dashboard>/login/verify?mfa=1&next=…`; all set `fp_mfa`, and
`POST /auth/mfa/verify {code}` (TOTP or recovery code) then signs in. Codes are
RFC 6238 (SHA-1, 30 s, 6 digits, ±1 step), never accepted twice (the step and
a recovery code are claimed by a conditional `UPDATE`, so concurrent requests
cannot share a code); 10 wrong codes a day pause code sign-in for the rest of
the day (429), email the account (`mfa_locked`, en/de) and log
`user.mfa_locked`; the secret is
Fernet-encrypted under a key derived from `FENCEPOST_SECRET_KEY`, so rotating
that key disables enrolled authenticators (recovery codes keep working). The
dashboard has the second sign-in step on `/login/verify` and the enrolment in
Settings → Two-factor authentication (QR + manual key, recovery codes shown
once, new codes, turn off). SSO is not built.

**Org-wide requirement** (`services/org_mfa.py`): `PUT /api/v1/org/mfa-requirement
{required, graceDays: 0|7|14}` (owner only, a signed-in owner who has TOTP; 409
`org_mfa_self_first` otherwise). Turning it on emails every member without TOTP
(`org_mfa_required` template, en/de) and is audited (`org.mfa_required`,
`org.mfa_required_notified`; off: `org.mfa_not_required`). `GET /org/settings`
returns `mfaRequired`, `mfaGraceDays`, `mfaRequiredAt`, `mfaDeadline`; members
carry `mfaEnabled`. Once `mfa_required_at + grace` has passed, a member without
TOTP gets 403 `org_mfa_required` from `org_role` (every `require_org` /
`get_site_checked`) and from the endpoints that gather the caller's orgs
themselves (`dash_ctx`, `/sites`, portfolio, billing; `usable_org_ids`).
`/auth/me` (with `mfa_restricted`, `mfa_deadline` and per-org `mfa_required`,
`mfa_deadline`, `mfa_restricted`), `/auth/mfa/*`, sessions and logout stay
open, so enrolment works. The deadline is the same for everybody: someone who
joins or turns TOTP off afterwards is limited at once. Management tokens are
never affected.

### Admin panel (`admin/`)

The operator's panel (the dashboard's `(admin)` group on `FENCEPOST_ADMIN_URL`)
talks to `/admin/v1/*` (`admin/api.py`; endpoint list in its docstring).

- **Access** (`admin/access.py`): a signed-in user who is an admin
  (`users.is_admin`, read with `getattr` until the registration columns exist,
  or an address in `FENCEPOST_ADMIN_EMAILS`) **and** whose session passed TOTP
  within `FENCEPOST_ADMIN_SESSION_MAX_AGE` (`user_sessions.mfa_verified_at`,
  stamped by `POST /auth/mfa/verify`, the enrolment's activation and `POST
  /admin/v1/session/step-up`). Refusals: 401 signed out; 403 with
  `detail.code` `not_admin`, `mfa_not_enrolled` or `mfa_required`. Management
  tokens never qualify. Admin sign-in links: `POST /admin/auth/magic-link`
  (only admins get one; same answer for anyone) → `<admin>/admin/login/verify`.
- **Audit**: every write adds an `admin_audit` row (actor, action, target,
  before/after JSON, note) in the same transaction — a table of its own, so it
  survives the deletion of what it describes.
- **KPIs** (`admin/kpis.py`): computed per request from Postgres (users, orgs,
  sessions, sites, keys, `usage_hourly`, `audit_log`, `fake_stripe_objects`)
  and ClickHouse (pay-per-crawl ledger totals, last event per region). What
  this deployment cannot measure comes back as `{"available": false,
  "reason"}`: registration columns before they exist, invoices with live
  Stripe (not mirrored), ClickHouse/decide when not configured. Recent errors
  are the WARNING+ records of this process (`admin/logbuffer.py`).
- **Actions**: suspend/unsuspend a user (sessions revoked, sign-in refused) or
  an org (sites suspended, its API answers 403), set a plan (database only,
  `orgs.plan_override_at`; Stripe is not touched), extend a trial, send a
  sign-in link, end sessions, toggle `is_admin` (never the last admin; needs
  the column), delete a user/org through `services/dataops.py` (two-step
  confirmation token).
- **Legal documents** (`services/legal.py`, table `legal_documents`): one
  draft per document × locale, published versions per locale under one
  version string (`YYYY-MM-DD`, `.2`, …). Bodies are the dashboard's
  structured `LegalDoc` JSON with `{{key}}` company placeholders (why not
  Markdown: the website renders that structure directly, section ids stay
  stable anchors across languages, the Impressum's label/value tables have no
  Markdown form). The first published version (`2026-10-20`) is
  `legal_seed.json`, generated from the dashboard's bundled texts and inserted
  on first use. Public: `GET /public/legal/{document}?locale=de|en` (company
  filled in, `Cache-Control: public, max-age=300`, ETag/304) and `GET
  /public/company`. The company profile (`company_profile`) also feeds the
  email footer (per-process cache, loaded at startup and on save).
- **Re-acceptance**: `services/legal.needs_reaccept(db, user)` lists terms /
  privacy whose latest `material_change` version is newer than every version
  the user accepted; `GET /auth/legal/pending`, `POST /auth/legal/accept
  {document, version}` (current version only) writes a `legal_consents` row
  with `source='reaccept'`, the /24 or /48 network and the user agent's sha256.
  `current_version(document)` keeps its synchronous signature (cache filled at
  startup, on publish and on every `needs_reaccept`).
- **Broadcasts** (`services/broadcast.py`): publishing a material terms or
  privacy change with an audience (`all` users with a proven address, or org
  `owners`) snapshots the recipients (unique per user × document × version),
  then an in-process worker sends the `legal_update` email (de, en, or both
  when the user's language is unknown) through the normal emailer at
  `FENCEPOST_BROADCAST_PER_SECOND`, up to 3 attempts per recipient, and is
  resumed at startup. A recipient left `sending` by a crash is marked failed,
  never re-sent on its own; "Retry failed" in the panel requeues those.

### Pay-per-crawl statements (stage 0, `services/crawl_statements.py`)

Nothing is settled: a statement is what one site would bill one crawler
operator for one calendar month (UTC) — a negotiation basis and evidence for
the site owner's own invoice. Gated by `pay_per_crawl` (Growth+).

- **Source**: the append-only ClickHouse `crawl_ledger` decide writes, read
  from the site's own data region only, aggregated at read time. Not copied
  into Postgres: the ledger already lives where the site's data must live, is
  kept 400 days, and is the row each `crawler-receipt` header points at; a
  frozen monthly snapshot comes with stage 1 (invoicing).
- **Billable** = `outcome = 'charged' AND verified = 1 AND signed = 1` with a
  `receipt_id` (Web Bot Auth signature, not only an IP range;
  `infra/clickhouse/007_crawl_receipts.sql`). Reported separately and never
  billed: charged but unsigned, unverified/spoofed claims, HTTP 402 not
  accepted, monitor would-charge. Commission: `PAY_PER_CRAWL_COMMISSION_PCT`
  of the gross, rounded down to the micro-dollar, labelled "would apply once
  settlement is live". Amounts are integer micro-dollars.
- `GET /api/v1/monetize/statements?month=YYYY-MM` (default: the current month;
  the last 12 months) → operators with line items per (family, price), gross,
  commission, net, unsigned/declined/monitor/unverified counts, site-level
  `notBillable`, totals.
- `GET /api/v1/monetize/statements/{month}/{operator}?offset=&limit=` → the
  operator's statement plus one page (≤ 500) of receipts, oldest first.
- `GET …/{operator}/export?format=csv|pdf&lang=en|de` → **CSV**: every receipt,
  streamed in keyset pages of 50k (stable header
  `crawl_statements.CSV_COLUMNS`, formula cells neutralised). **PDF**: fpdf2
  (pure Python, core font, no system libraries — simpler and sturdier than a
  print-styled page, and an actual file to attach): summary sentence, line
  items, commission, not-billable counts, the first 1,000 receipts and the
  SHA-256 over the CSV's `receipt_id` column (one id + `\n` per line, file
  order), so the PDF attests to its CSV.
- **No ClickHouse configured** (dev, tests, e2e): a deterministic demo
  (41,200 signed OpenAI requests at $0.002), `demo: true`, header
  `X-Fencepost-Demo: 1`, `-demo` file names, a DEMO line in the PDF. **A
  configured store that fails is a 503**, never demo numbers: statements are
  evidence (a ledger without 007 says which migration to apply).
- **Admin**: `GET /admin/api/kpis/revenue` has `pay_per_crawl.months` (last 6:
  billable requests, gross, commission, sites, over every region), shown on
  the admin Revenue screen with the test-mode label.

### Data deletion and export (DPA)

Owner-only, signed-in users only (management tokens are refused). Destructive
calls are two-step: without `confirm` they change nothing and return
`{confirm_required, confirm_token, expires_in: 600, will_delete}` (the token
works **once**; a refused action, e.g. a typo in the typed confirmation,
leaves it usable) (row counts
per table); repeating the call with `{"confirm": "<token>"}` within 10 minutes
executes it. The token is bound to the action, the target and the caller.

- `POST /api/v1/sites/{id}/purge {scope: "all"|"analytics"}` — ClickHouse
  `ALTER TABLE … DELETE WHERE site_id = …` on `events`, `events_hourly`,
  `crawl_ledger` and `features` in the site's **own** data region only, then
  (scope `all`) the site and every Postgres row that references it. ClickHouse
  mutations are asynchronous (seconds to minutes; `system.mutations` shows
  progress); a table missing on a store is reported `absent`, any other error
  aborts before Postgres is touched (retry is safe). Audit: `site.purged` /
  `site.analytics_purged`. `DELETE /api/v1/sites/{id}` and the Settings
  screen's site deletion do the same as scope `all`.
- `POST /api/v1/orgs/{id}/delete` — purges every site's analytics, cancels the
  Stripe subscription through the gateway, then deletes the org and all its
  rows (sites, keys, policies, members, tokens, invites, alert rules, branding,
  its audit log …). The receipt is returned and logged on `fencepost.dataops`.
  User accounts stay (they may belong to other orgs).
- `POST /api/v1/account/delete {delete_owned_orgs?, confirm_email?, code?}` —
  deletes the caller's own user (sessions, MFA, memberships, notification
  preferences, pending email changes, used sign-in link nonces). Refused with
  409 `{code: "last_owner", orgs}` while the caller is the only owner of an
  org that other people belong to (make one of them owner first:
  `PATCH /api/v1/orgs/{id}/members/{user} {role: "owner"}`); orgs only the
  caller belongs to are deleted with the account as above, once
  `delete_owned_orgs` acknowledges them (409 `owned_orgs` otherwise). The
  confirm step also needs `confirm_email` = the account's address (400
  `confirm_email`) and, with MFA on, a TOTP or recovery `code`. The email is
  replaced by `deleted-user:<id>` in the audit logs of the orgs that remain.
  The operator CLI keeps `--delete-owned-orgs` for every owned org.
- `POST /api/v1/orgs/{id}/ip-prefix/search {prefix, site_id?}` and
  `POST /api/v1/orgs/{id}/ip-prefix/delete {prefix, site_id?, confirm,
  confirm_text}` — data-subject requests (`services/dsr.py`). The prefix is
  what the person typed (an address, a /24 or a /48), normalised to the stored
  spelling (422 `ip_prefix_invalid` / `ip_prefix_length` otherwise). Search is
  the dry run: per site, in its **own** region only, the `events` rows of that
  network (count, first/last seen) and the `crawl_ledger` / `features` rows of
  the same requests (matched by `request_id`; neither table stores the
  network), plus a `confirm_token` and the `confirm_text` to type. Delete needs
  both (400 `confirm_prefix`) and runs lightweight `DELETE FROM` (ledger and
  features first, events last; synchronous on 24.x) and returns the receipt
  (`fencepost-ip-prefix-deletion/1`, the dashboard's downloadable
  confirmation), audited as `data.ip_prefix_deleted`. A region without a
  configured store is reported `not_configured` and never claimed as
  searched; with none at all the delete answers 409 `dsr_no_store`.
  `events_hourly` (counts without any network) is not touched; ledger rows
  older than the events' 30-day TTL cannot be tied to a network. Owners only
  (signed in); the admin panel has the same pair under
  `/admin/v1/orgs/{id}/ip-prefix/*` (admin audit `org.ip_prefix_deleted`).
- `GET /api/v1/orgs/{id}/export?format=json|zip&analytics=0|1` — every Postgres
  row of the org (secret hashes and encrypted TOTP seeds left out), the
  members' accounts and, with `analytics=1`, daily per-family/verdict request
  counts per site from its own region. Audit: `org.exported`.

Postgres deletion and export walk the foreign keys in `Base.metadata`
(`services/dataops.py`), so a new table is covered as soon as it declares its
foreign key. Operators run the same operations from the CLI (it asks you to
type the id back unless `--yes`; audit actor `operator-cli:<user>`):

```bash
uv run fencepost-control admin purge-site <site_id> [--analytics-only] [--yes]
uv run fencepost-control admin delete-org <org_id> [--yes]
uv run fencepost-control admin delete-user <email> [--delete-owned-orgs] [--yes]
uv run fencepost-control admin export-org <org_id> -o export.zip [--analytics]
```

Dashboard/management API (`/api/v1/*`, session cookie **or** `Authorization:
Bearer <mgmt token>`, org-scoped):

- `orgs` — CRUD, members (`POST …/members {email, role}` sends an **invite**,
  `{id, email, role, status, expires_at}`; nobody joins before accepting it;
  `PATCH …/members/{user}` role change), mgmt tokens
  (secret shown once; expiry enforced, see "Sessions, cookies, CSRF, rate limits"), audit log. Role rules live in `services/team.py`: only owners grant or
  touch the owner role, and the last owner can be neither demoted nor removed
- `orgs/{id}/sites` + `sites/{id}` — sites CRUD (plan limits enforced). A
  site's `status` follows billing and is not writable (`PATCH {status}` → 422
  `site_status_readonly`)
- `sites/{id}/keys` — create (`fp_live_…`/`fp_test_…`, secret shown **once**,
  sha256 at rest), rotate (old key gets a 24h overlap window), masked list
- `sites/{id}/policy` — GET current, `PUT …/draft`, `POST …/compile`
  (validates, bumps version, writes `route_rules` + audit log). Compiled JSON
  is exactly the contract the Go decision API consumes.
- `sites/{id}/robots.txt` — Disallow lines for families the active policy blocks
- `sites/{id}/allowlist` — CRUD
- `bot-families` — read-only catalog
- `sites/{id}/usage` — hourly counters; `sites/{id}/events` — ClickHouse proxy,
  or deterministic demo data (`"demo": true`) when `CLICKHOUSE_URL` is unset
- `sites/{id}/alert-rules` + `alert-events` — alert rules CRUD and fired events (deleting a
  rule deletes its events). Rule destinations are validated: `{destination_id}`
  of this site, `{owner: true}`, inline `{type: "slack", url}` only on
  `hooks.slack.com/services/…`, inline `{type: "email", to}` only to members of
  the org (others are also skipped at delivery for rows written earlier);
  webhooks only as destinations (422 `inline_destination_kind`). The Slack
  sender re-checks the host and posts without redirects, proxies or private
  addresses
- `orgs/{id}/billing` — summary, `POST …/checkout`, `POST …/portal` (`{"plan"?}` deep-links
  to confirming a plan change), `GET …/invoices`, `PUT …/spend-cap`; `GET /api/v1/billing/plans`.
  Checkout, portal and spend cap are owner-only.

## Table publisher (multiple PoPs)

`services/table_publisher.py` ships the bot tables (`FENCEPOST_BOTS_FILE`,
else `packages/bots/bots.json`) and every site's latest compiled policy —
exactly what `/internal/v1/policies/{site}` serves, monitor-only on a plan
without enforce — to every decide PoP through S3-compatible object storage:

1. `bundles/<seq>/bots.json` and `bundles/<seq>/policies.json`, then
   `latest.json`: a manifest naming both files with SHA-256 and size, signed
   with Ed25519 (`FENCEPOST_TABLES_SIGNING_KEY`). Payloads first, pointer last.
2. `PUBLISH <channel> <seq>` on `FENCEPOST_REDIS_URL`; a failed notification
   is only logged, decide's poll catches up.
3. `seq` is the publish time in ms, never below the previous seq + 1, so
   several control replicas can publish without coordinating. A bundle whose
   two checksums equal the published ones is not written again — unless
   more than half of its validity has passed: the manifest carries
   `not_after` (7 days) and `environment` (`FENCEPOST_ENVIRONMENT`), and
   decide refuses an expired manifest or one for another environment, so the
   periodic publish re-signs unchanged bundles in time.

Triggers: any commit that writes a non-draft policy, changes an org's `plan`
or deletes a site (SQLAlchemy `after_flush`/`after_commit` hooks, debounced
2 s; bulk `UPDATE` statements bypass them and are covered by the periodic
publish), every `FENCEPOST_TABLES_PUBLISH_INTERVAL` seconds, and the CLI:

```sh
uv run fencepost-control tables keygen            # FENCEPOST_TABLES_SIGNING_KEY + decide's TABLES_PUBLIC_KEY
uv run fencepost-control tables publish [--force] # publish now (and notify)
uv run fencepost-control tables status            # the live manifest, signature checked
```

`services/s3.py` is a small SigV4 client (no SDK; verified against the AWS
signature example and a real MinIO). Decide's side, the bundle format and
the verification steps: `services/decide/README.md` → "Table publisher";
deployment: `docs/deploy/coolify.md` §10a.

## Serving the dashboard

The SvelteKit dashboard (apps/dashboard) talks to a flat **dashboard-compat
API** under `/api/v1` whose paths, query params and response shapes mirror its
client (`src/lib/api/index.ts` + `metadata.ts`) exactly — a wrong shape shows
up in the dashboard as a "could not be loaded" banner (it never substitutes
mock data). To run it against real data:

```bash
export FENCEPOST_CLICKHOUSE_URL='http://fencepost:fencepost@localhost:8123/?database=fencepost'
FENCEPOST_ADMIN_EMAILS=you@example.com uv run python -m fencepost_control.seed  # lab org owned by you
uv run uvicorn fencepost_control.main:app --port 8000
# dashboard: PUBLIC_CONTROL_URL=http://localhost:8000 pnpm dev  (or pnpm dev:split from the root)
```

Every call needs a session (or a management token); the site comes from the
caller's orgs (optional `?site=<id>` to pick one). CORS is enabled for
`FENCEPOST_CORS_ORIGINS` + `FENCEPOST_DASHBOARD_URL` + `FENCEPOST_SITE_URL` with
credentials. (`FENCEPOST_OPEN_DASHBOARD=1`, which resolves every call to the
first active site without a session, exists only as a pytest fixture and is
refused outside `dev`/`test`.)

Endpoints (all `GET` unless noted; `range` ∈ `1h|24h|7d|30d`):

- `/sites` — visible sites (`{id, name, domain}`)
- `/stats/overview?range=` — headline numbers + previous period + % deltas
- `/stats/verdicts?range=`, `/stats/classification?range=` — bucketed
  per-class series (current, and current+previous); classes are
  `human | verified_search | verified_ai_crawler | unverified_automation | unknown`,
  derived from family+verified+score in one documented function
  (`services/classification.py::classify_event`)
- `/stats/http?range=`, `/stats/routes?range=`, `/stats/scores?range=` —
  method/status/mode mix, per-route class mix, 20-bin score distribution
- `/stats/group-volumes` — requests/day per policy family group
- `/stats/geo?range=`, `/stats/asns?range=`, `/stats/ja4?range=` — metadata
  breakdowns (country, origin network with 16-point trend, TLS fingerprint)
- `/families`, `/families/recent` — per-family aggregates joined with the bot
  catalog and the current policy's action
- `/traffic?range=` — latest 60 sampled requests with sparkline + signals
- `/routes/observed` — observed route patterns by volume
- `/policy` (GET) / `/policy` (PUT) — the compiled PolicyDoc; PUT validates,
  compiles (same compiler as `POST /sites/{id}/policy/compile`), bumps the
  version and writes the audit log, so dashboard edits reach
  `GET /internal/v1/policies/{site}` for the decision API
- `/sdk/health`, `/sdk/status`, `POST /sdk/rotate-key`
- Alerts (`api/dashboard_alerts.py`): `GET /alerts/kinds` (every kind with its threshold
  spec), `GET|POST /alerts/rules`, `PATCH|DELETE /alerts/rules/{id}`, `GET|POST
  /alerts/destinations`, `PATCH|DELETE /alerts/destinations/{id}`, `POST
  /alerts/destinations/{id}/test`, `POST /alerts/destinations/{id}/rotate-secret`,
  `GET /alerts/destinations/{id}/deliveries`,
  `GET /alerts/events?kind=&days=&undelivered=&before=&limit=`.
  System kinds (low_confidence, weekly_digest, anomaly, content_theft) are listed as
  `sys_<kind>` until first changed; `enabled=false` pauses their scan for the site, they
  cannot be deleted. Their `destinations` hold `"owner"` (email the org owner, the default;
  a rule without entries means the same) and/or destination ids, at least one. Destinations
  are email, Slack incoming webhooks on `FENCEPOST_SLACK_RESPONSE_HOSTS` or generic signed
  webhooks (see "Alert webhooks" below); URLs are masked in responses. A test send uses the
  real path: alert emailer (console unless both Resend vars are set) or a real webhook POST
- `/billing` (plan, trial end, usage, overage, subscription, invoices, plans,
  `canManage`), `POST /billing/checkout`, `POST /billing/portal`,
  `PUT /billing/spend-cap` (owner-only; resolves the org even when every site
  is suspended)
- Settings (`api/dashboard_org.py`): `GET /org/me` (caller's role), `GET /org/members`,
  `PATCH|DELETE /org/members/{user}`, `GET|POST /org/invites`, `POST
  /org/invites/{id}/resend`, `DELETE /org/invites/{id}`, `GET /invites/{token}` +
  `POST /invites/{token}/accept` (signed-in user with the invited email), `GET|POST
  /org/tokens`, `DELETE /org/tokens/{id}`, `GET|PATCH /org/settings`, `GET /org/sites`,
  `PATCH /org/sites/{id}`, `DELETE /org/sites/{id}` (owner, body `{confirm: <site name>}`;
  deletes every row that references the site, ClickHouse rows age out with the TTL),
  `GET /org/audit?limit=&offset=`. The dashboard calls this compat layer rather than the
  session API because it does not know org ids and must work in open lab mode (which acts
  as owner); both layers share the rules in `services/team.py` / `services/alert_config.py`
- `/blocked?range=` — families the policy blocks/limits (ClickHouse counts
  joined with the compiled policy to explain why: family override, route rule
  or site default; demo fallback without ClickHouse) plus the allowlist;
  `POST /blocked/action {family, action: allow|block|limit|clear}` sets or
  clears `family_actions[family]` via the compiler (new version + audit log),
  which the decision API applies on its next 60 s policy refresh. Decision
  precedence: allowlist > family_actions > route rule > default.

Low-confidence flow: the hourly job
(`fencepost_control.services.jobs.run_hourly_tasks`, started alongside the
daily one by `FENCEPOST_ENABLE_SCHEDULER=1`) scans ClickHouse for unsure-band
events (score 20–60) on enforced traffic, and for each family×route group over
`FENCEPOST_LOWCONF_MIN` emails the org owner two action links
(`GET /actions/low-confidence?token=<itsdangerous-signed, 7-day expiry>`). The
GET only shows a confirmation page (mail scanners open every link); its form
`POST`s the token and that blocks or allows the family through the same
`family_actions` mechanism, and
records an `alert_events` row (kind `low_confidence`). Emails go through the
Emailer abstraction: with the default empty `FENCEPOST_RESEND_API_KEY` /
`FENCEPOST_ALERT_FROM` they are only logged to the console.

Weekly digest: `run_weekly_digest` (same scheduler loop) sends each org owner a
"Your week in bots" summary — the week's requests and automated share with
deltas, the top families, anything seen for the first time, and exactly one
recommendation (enforce after enough monitor data → an unsure family → a rising
unverified share → or "nothing needs your attention"). It fires only on
`FENCEPOST_DIGEST_WEEKDAY` (default `monday`, empty disables it) and writes a
`weekly_digest` alert_events row per site and ISO week, so re-runs never
double-send. Without ClickHouse the digest is skipped rather than guessed, and
delivery is gated exactly like the low-confidence mail.

Tracing: set `FENCEPOST_OTEL_ENDPOINT` and install the optional extra
(`uv sync --extra otel`) to export OTLP spans — FastAPI requests and httpx
calls are auto-instrumented, with explicit `clickhouse.query` spans on top.
Tracing never blocks a boot: a missing package or a broken exporter is logged
and the control plane starts anyway.

Anomaly detection and content-theft radar (hourly, alongside the
low-confidence scan). The job learns a baseline for every route, every bot
family and every route's block rate: the median and MAD of the same hour of
day over the last 14 days (all hours while a key has fewer than 7 such
samples; keys under 50 events in 14 days are ignored as noise). An hour is
flagged when its robust z-score is at least `FENCEPOST_ANOMALY_Z` (default 4)
**and** it moved by at least max(`FENCEPOST_ANOMALY_MIN_DELTA` (default 30),
50% of normal) requests — so 3 → 9 never alerts. Drops are reported only for
routes that usually see 100+ requests an hour, since a sudden drop can mean
the SDK stopped reporting. A family or route with no history serving 200+
requests in an hour is flagged as new (once the site has 24 h of history).
Owners get one bundled email per run (kind `anomaly`, never repeated within
6 h). The content-theft radar calls a route fresh when Fencepost recorded its
first request within the last 48 h — an approximation of "published", not the
same thing: pages that existed before install, or went 30 days (the event
retention) without a visit, look fresh too. It alerts (kind `content_theft`,
once per route, ever) when 3+ automated families or 2+ networks of
unverified automation fetch the route within 15 minutes of that first
request; humans and verified search engines never count.
`GET /api/v1/stats/most-scraped?range=1h|24h|7d|30d` ranks routes by automated
requests (families, top family, automated share). Like every alert email,
these only log to the console unless both `FENCEPOST_RESEND_API_KEY` and
`FENCEPOST_ALERT_FROM` are set.

Slack alerts: add a Slack destination to an alert rule (`{"type": "slack",
"url": "<incoming webhook>"}`). Alerts about a single bot family arrive as
Block Kit messages with **Block <family>**, **Allow <family>** and **Open in
Fencepost** buttons. With a plain incoming webhook, Block and Allow are signed
links (7 days) that open a confirmation page; confirming applies a site-wide
override (a new audited policy version, actor `slack-link`) — a GET never acts,
so link previews cannot trigger anything. For one-click buttons inside Slack,
create a Slack App with Interactivity, point its Request URL at
`https://<control-plane>/slack/interactions` and set
`FENCEPOST_SLACK_SIGNING_SECRET`. Every request's `X-Slack-Signature`
(HMAC-SHA256 over `v0:<timestamp>:<body>`) is checked and rejected after 5
minutes; the action applies only to the site and family signed into the
button, is recorded as `slack:<user id>`, and the message is updated in place.
No bot token is needed. Without the secret the endpoint returns 503.
`FENCEPOST_SLACK_RESPONSE_HOSTS` (default `hooks.slack.com`) limits where
message updates go. Nothing is sent to Slack unless a destination is
configured. Slack messages (title, summary, field labels, buttons, the
outcome line after a click) and the `/slack/action` confirmation and result
pages are in the org owner's language, like the emails; the pages fall back to
the browser's `Accept-Language` when the owner has none set or the link names
no site, and escape every value they show.

System alerts to destinations: the four scans (low confidence, weekly digest,
anomaly, content theft) deliver through `services/alerts.deliver_system_alert`
to their per-site rule's targets — the org owner by email (default) and/or the
site's destinations picked on the Alerts page. Configuration is per site,
like the destinations themselves. Email (owner or any address) goes through
the alert emailer with the alert's kind, so `notification_preferences` and
one-click unsubscribe apply per recipient; Slack and webhooks belong to the
organization and have no per-person switch. Each email destination gets the
kind's own template in its address's language; Slack and webhooks the
owner's.

Alert webhooks (`services/webhooks.py`, docs page `/docs/alert-webhooks`):
one JSON POST per alert, schema `fencepost.alert.v1`, headers
`X-Fencepost-Event`, `X-Fencepost-Delivery` (event id, stable across
retries), `X-Fencepost-Timestamp` and `X-Fencepost-Signature: v1=<hex>`
(HMAC-SHA256 of `<timestamp>.<body>`; receivers refuse > 5 min skew). The
per-destination secret (`whsec_…`) is Fernet-encrypted under a key derived
from `FENCEPOST_SECRET_KEY`, returned once on create and on
`rotate-secret`; after a rotation the previous secret signs too for 24 h.
SSRF: `https://` only, no credentials in the URL, the host is resolved on
save and again at connect time by a custom httpcore network backend that
refuses the connection when any address is non-global (private, loopback,
link-local, CGNAT, multicast, reserved; IPv4-mapped, 6to4 and NAT64 IPv6
unwrapped) and then connects to the vetted address (DNS-rebinding safe);
redirects are never followed, environment proxies are ignored, 5 s connect /
10 s total timeout. Every attempt is a `webhook_deliveries` row; the last 50
per destination are kept. Plan-gated like the other destinations (`alerts`,
Starter and up). Test sends are one synchronous attempt.

Durable delivery queue (`services/webhook_queue.py`): a fired alert writes one
`webhook_outbox` row per webhook destination (event id, payload, status,
attempts, `next_attempt_at`, lease, last error) in the same session and commit
as the alert event; nothing is posted inline. A worker started with the
scheduler tasks — on every replica, independent of `FENCEPOST_ENABLE_SCHEDULER`
(`FENCEPOST_WEBHOOK_WORKER`, default `true`; polls every
`FENCEPOST_WEBHOOK_QUEUE_INTERVAL` seconds, default 5) — claims up to 20 due
rows by leasing them with a conditional UPDATE (on Postgres the candidate
SELECT adds `FOR UPDATE SKIP LOCKED`, so replicas never wait on or double-send
each other's rows; SQLite gets the same guarantee from the UPDATE alone), sends
one attempt each, concurrently and outside a transaction, then records it and
reschedules while it still holds the lease. Retryable failures (network errors,
timeouts, 408, 429, 5xx) wait 2 s, 10 s, 1 min, 5 min, 30 min, 2 h, 6 h (±20 %
jitter), at most 8 attempts and 24 h after the alert; any other answer, a
blocked address, a paused or deleted destination is final (`failed`). The
payload, and so `X-Fencepost-Delivery`, is the same on every attempt; signature
and timestamp are fresh. A row left `sending` by a worker that died is
reclaimed once its 5-minute lease runs out, so delivery is at least once.
Rows still queued survive a restart. Finished rows are pruned hourly (`done`
after 3 days, `failed` after 30). The delivery log endpoint adds each event's
queue state (`pending`, `retrying` + `nextAttemptAt`, `retried`, `delivered`,
`failed`) and queued events without an attempt yet (`attempt` 0). Slack
destinations still post inline without retries (open in TODO.md).
`FENCEPOST_WEBHOOK_ALLOW_PRIVATE` (default `false`) is a **test fixture**:
it allows http:// and private targets (the e2e suite's local receiver) and
is refused outside `dev`/`test`.

llms.txt: `GET /api/v1/sites/{id}/llms.txt` serves a managed
[llms.txt](https://llmstxt.org) as `text/markdown`, next to the generated
robots.txt. Owners and admins set title, summary and link sections with
`PUT /api/v1/sites/{id}/llms`. Fencepost appends an "Allowed for AI" section
built from the active policy — where AI search engines and agents are allowed
or blocked, what happens to training crawlers, per-crawler overrides — so the
file always matches what the decision API enforces.

Metrics: `GET /metrics` serves Prometheus exposition text —
`fencepost_decisions_total{site,name}` and `fencepost_blocked_total{site,name}`
from `usage_hourly`, `fencepost_sites_total`, `fencepost_events_ingested_total`
(last hour, omitted when ClickHouse is absent rather than reported as zero)
and process uptime. Outside dev/test it needs `Authorization: Bearer
$FENCEPOST_METRICS_TOKEN` (the app refuses to start without a token while
metrics are on). Results are cached for 30 s so frequent scrapes cannot
become a database load problem, and an unreachable ClickHouse degrades to the
Postgres-backed counters instead of failing the scrape. Point Grafana at it
directly.

Stats are aggregated from the ClickHouse `events` table (see
`infra/clickhouse/001_events.sql`) with parameterized HTTP queries. When
`FENCEPOST_CLICKHOUSE_URL` is unset or ClickHouse errors, every stats endpoint
serves deterministic demo payloads (`"demo": true` where the shape allows an
extra field) and never 500s.

Internal API (`/internal/v1/*`, header `X-Internal-Token`):

- `GET /entitlements` with `X-Fencepost-Key: <secret>` (the old `?key=` query
  is gone) → `{site_id, plan, status, region, domains}`; 404 unknown or
  expired, 402 when suspended; updates `last_seen_at/_host`. With
  `X-Fencepost-Key-Hash: <sha256 hex>` instead it answers the same for the
  key with that hash without touching `last_seen_*`: decide's background
  revocation re-check of license JWTs (claim `kh`). `domains` (≤ 50) is
  signed into the license and binds Web Bot Auth signatures
- `GET /policies/{site_id}` → latest compiled policy JSON
- `POST /usage` → batched hourly counters, upserted into `usage_hourly`
- `POST /heartbeats` → `{sites: [{site_id, seen_at}]}` from decide (about once
  a minute): moves `sites.sdk_last_seen_at` forward (never back, never past
  now; unknown sites skipped). `GET /api/v1/sdk/status` and the portfolio rows
  (`sdkHeartbeat`, `sdkLastSeen`) take the later of it and the keys'
  `last_seen_at`: `ok` within 10 minutes, `stale` after, `never` before the
  first report (`services/heartbeat.py`)

Webhooks: `POST /webhooks/stripe` (`services/jobs.apply_stripe_event`) —
`checkout.session.completed` and `customer.subscription.created` activate the
plan, `customer.subscription.updated` mirrors status / plan (from the price
lookup key) / `cancel_at_period_end` / period end onto the org,
`invoice.payment_failed` starts a 7-day grace (once per dunning cycle: Stripe's
retries do not extend it), `invoice.paid` ends the grace and un-suspends,
`customer.subscription.deleted` (or status `canceled`) downgrades to free.
Every branch is idempotent because Stripe does not guarantee order.
New orgs get a 14-day growth trial; the daily job
(`fencepost_control.services.jobs.run_daily_tasks`) enforces trial/grace expiry
and spend caps, reports metered usage to Stripe, and evaluates alert rules
(new family / traffic spike / block-rate jump → console email + Slack webhook).

## Offline billing (FakeStripe)

With `FENCEPOST_STRIPE_SECRET_KEY` unset the gateway is `FakeStripe`
(`services/fake_stripe.py`), a complete test-mode stand-in:

- **Checkout**: Upgrade on the Billing screen opens
  `<dashboard>/fake-stripe/checkout/<cs_id>`, labelled "TEST MODE – no real
  payment": plan, price, a VAT estimate (Austrian 20% for AT and for EU
  customers without a VAT ID, 0% reverse charge with a valid-looking EU VAT
  ID, 0% outside the EU), email, card fields. Stripe's test cards decide the
  outcome: `4242 4242 4242 4242` succeeds, `4000 0000 0000 0002` and
  `…9995` decline, `4000 0025 0000 3155` shows a fake 3-D Secure step,
  `4000 0000 0000 0341` is declined at checkout but can be saved in the
  portal, where every later charge fails (dunning). Real card numbers are
  refused, as in Stripe test mode. "← Back" goes to the cancel URL:
  `/billing?status=cancelled&plan=<plan>` (the Billing screen keeps the plan
  selected and offers a retry) or, with `return_to: "onboarding"` in the
  checkout request, `/onboarding?status=cancelled` (the wizard's plan step).
  Success always returns to `/billing?status=success`. An org with a live
  subscription gets 409 instead of a second Checkout.
- **Customer Portal**: Manage billing opens `<dashboard>/fake-stripe/portal/<bps_id>`:
  change plan (prorated estimate before confirming; upgrades are invoiced
  immediately, downgrades become a credit balance), cancel at period end,
  resume, update card (with 3-D Secure), invoice history with a downloadable
  HTML invoice marked TEST (`GET /fake-stripe/invoices/<in_id>`), pay an
  open invoice, and a "Simulate renewal" test-clock button.
- Every state change is emitted as the event Stripe would send
  (`customer.subscription.created/updated/deleted`, `invoice.paid`,
  `invoice.payment_failed`, `checkout.session.completed`), signed with
  Stripe's `t=…,v1=…` scheme with a secret derived from
  `FENCEPOST_SECRET_KEY` (never a published constant) and applied through
  the same verify → `apply_stripe_event` path as `POST /webhooks/stripe`.
- Objects live in the `fake_stripe_objects` table, so sessions, subscriptions
  and invoices survive a restart.
- Only in `dev`/`test`: the hosted-page API (`/fake-stripe/api/*`) and
  FakeStripe events on `POST /webhooks/stripe`. Elsewhere the app starts on
  FakeStripe only with `FENCEPOST_BILLING_OFFLINE=1`; then nobody can buy a
  plan and `POST /webhooks/stripe` answers 404 to every event, signed or not
  (a published fake secret must never activate a paid plan). The startup log
  says which mode runs (`billing: live Stripe …` / `billing: OFFLINE …` /
  `billing: FakeStripe (offline, dev/test) …`).

## Going live with Stripe

Nothing in the code changes; only configuration.

1. **Products and prices** (Stripe Dashboard → Product catalogue), all EUR,
   recurring monthly, tax behaviour "exclusive":

   | Product | Price | Lookup key |
   | --- | --- | --- |
   | Fencepost Starter | €29 / month | `fencepost_starter_monthly` |
   | Fencepost Growth | €149 / month | `fencepost_growth_monthly` |
   | Fencepost Agency | €399 / month (entry price) | `fencepost_agency_monthly` |
   Prices are found by lookup key (`services/plans.py`), never by id. An
   existing `fencepost_scale_monthly` price (the pre-2026-10 name) still maps
   to Agency, so a subscription on it keeps working until it is migrated.

   Overage (open): the daily job already sends one meter event per customer
   and day to a Billing Meter named `fencepost_decisions` (`identifier` =
   `<customer>:<day>`, so re-runs do not double count), and Checkout adds a
   price with lookup key `fencepost_decisions_metered` when one exists. The
   meter counts **all** decisions, though, while overage (€12 per additional
   1M, pro-rated) is only what exceeds the plan's included amount, so a flat
   metered price would overcharge.
   Do not create that price until the included quota is modelled (e.g. one
   graduated metered price per plan whose first tier is free, swapped with
   the plan price). Until then overage is shown in the dashboard but not
   billed by Stripe.
2. **Customer Portal** (Settings → Billing → Customer portal): enable
   "Customers can switch plans" with the three plan prices, proration
   "prorate charges and credits", cancellation "at end of billing period",
   payment method updates and invoice history. Set the default return URL to
   `<dashboard>/billing`.
3. **Tax** (optional): register Austria in Stripe Tax, enable it and set
   `FENCEPOST_STRIPE_AUTOMATIC_TAX=1`. Checkout always collects the billing
   address and VAT IDs (`tax_id_collection`).
4. **Webhook endpoint** `https://<control-plane>/webhooks/stripe` with the events
   `checkout.session.completed`, `customer.subscription.created`,
   `customer.subscription.updated`, `customer.subscription.deleted`,
   `invoice.paid`, `invoice.payment_failed`.
5. **Environment** (secret store, never the repo):
   `FENCEPOST_STRIPE_SECRET_KEY=sk_live_…` (or `sk_test_…` for a staging
   account), `FENCEPOST_STRIPE_WEBHOOK_SECRET=whsec_…`,
   `FENCEPOST_DASHBOARD_URL` (success/cancel/return URLs). Outside dev/test
   an unset webhook secret means every webhook is refused.
6. **Smart Retries / dunning** (Settings → Billing → Subscriptions and emails):
   keep retries on and choose "cancel the subscription" after the last
   retry. Fencepost opens a 7-day grace at the first failed payment, the
   daily job suspends sites when it lapses, `invoice.paid` restores them.

Testing against a Stripe test account with the
[Stripe CLI](https://docs.stripe.com/stripe-cli):

```bash
stripe login
export FENCEPOST_STRIPE_SECRET_KEY=sk_test_…        # from the test-mode dashboard
stripe listen --forward-to localhost:8000/webhooks/stripe
# copy the printed whsec_… into FENCEPOST_STRIPE_WEBHOOK_SECRET, start the control plane
stripe trigger checkout.session.completed            # or use the dashboard with 4242 4242 4242 4242
stripe trigger invoice.payment_failed
```

`stripe trigger` fixtures carry no `metadata.org_id`, so they are logged as
"no matching org"; for a full run buy a plan from the Billing screen with a
test card and use a [test clock](https://docs.stripe.com/billing/testing/test-clocks)
to move the subscription through renewal and a failed payment (card
`4000 0000 0000 0341`).

## Plans

One module owns the catalogue and the feature matrix:
`src/fencepost_control/services/plans.py` (`PLANS`, `FEATURES`, every price
and rate a single constant). The API checks (`api/deps.require_feature`), the
Billing view, `/auth/me`, `GET /api/v1/plan`, `GET /api/v1/billing/plans` and
the dashboard's build-time copy (`apps/dashboard/src/lib/plans/catalog.json`,
regenerate with `uv run python -m fencepost_control.services.plans >
../dashboard/src/lib/plans/catalog.json`; `tests/test_plans.py` fails when it
drifts) all read it.

| Plan | Price / month | Sites | Requests / month | Adds |
| --- | --- | --- | --- | --- |
| free | €0 | 1 | 50,000 | monitor mode only, standard catalog, community support |
| starter | €29 | 3 | 500,000 | enforcement, GA4/Plausible exports, alerts (email + Slack) |
| growth | €149 | 10 | 5,000,000 | pay-per-crawl (beta), benchmarks + recommendations |
| agency | from €399 | unlimited | from 15,000,000 | portfolio, white-label reports, SLA, dedicated EU compute (copy) |

The numbers sit inside the owner's GTM ranges (Starter 29–49, Growth
149–199, Agency from 399, overage 10–15 €/1M, commission 15–20 %): each tier
is priced at the bottom of its range to keep the entry friction low while
the product has no references yet; raising one is a one-constant change.

- **Requests** are classified requests, i.e. decisions: the metered unit is
  the existing decisions counter (`usage_counters.decisions`).
- **Overage**: `OVERAGE_CENTS_PER_1M = 1_200` — €12 per additional 1M
  requests on paid plans, pro-rated to the cent. Fail-open: the volume is
  never a cutoff; traffic keeps being classified and the surplus is billed in
  arrears. The customer's spend cap (the daily job suspends above it) stays
  the only stop. Free has no card, so nothing is billed and nothing is cut.
- **Pay-per-crawl commission**: `PAY_PER_CRAWL_COMMISSION_PCT = 15` of every
  settled toll — shown in the product, the terms and (informational) on every
  monthly statement; settlement itself is not built (stage 0 = receipts and
  statements, see "Pay-per-crawl statements").
- **Trial**: a user's first org runs `TRIAL_PLAN = "growth"` for
  `trial_days` (14) without a card, enforcement included (zero-friction
  entry), then drops to free unless a plan was bought.
- **Gates** (`require_feature`, 402 with one detail shape
  `{error: "plan_required", feature, plan, required_plan, message, upgrade_url}`):

  | Feature | From | Enforced at |
  | --- | --- | --- |
  | `enforce` | starter | policy publish/compile (site default and route modes), site create/update with `default_mode=enforce`; free orgs are additionally served a monitor-only policy by `/internal/v1/policies/{site}` |
  | `analytics_export` | starter | `GET /export/human-traffic` |
  | `alerts` | starter | creating alert rules and destinations (email and Slack: Slack is a webhook POST, gating it apart buys only friction) |
  | `pay_per_crawl` | growth | `charge` actions / pricing in a policy, `GET /monetize`, `GET /monetize/statements…` (+ exports) |
  | `benchmarks` | growth | `GET /benchmarks`, `GET /recommendations` (consent stays editable) |
  | `portfolio` | agency | `GET /portfolio` |
  | `white_label` | agency | `PUT /whitelabel`, `GET /whitelabel/report` (and hiding the badge) |

  Route rules stay on Starter: they are how enforcement is scoped, so a
  Starter site without them could only enforce everywhere. Growth's "custom
  rules" are the charge rules and the client challenge on top. The site
  limit (1 / 3 / 10 / unlimited) is enforced on site creation.
- **Rename**: `scale` became `agency`. Migration `a9c4e7f2b1d0` rewrites stored
  `orgs.plan` / `orgs.intended_plan`; `normalize_plan` maps the legacy id on
  read, the lookup key `fencepost_scale_monthly` resolves to agency, and
  decide's `PlanQuota` accepts both.
- The lab seed org (`seed.py`, open dashboard) runs **Agency** without a
  trial, so the lab shows every feature.
