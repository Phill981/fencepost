# Access control

How customers and Fencepost staff get access to data, from `apps/control/src/fencepost_control/`. Items marked
**Policy** are commitments not enforced by code; **Plan** items do not exist yet.

## Customer access: roles

Every dashboard user belongs to one or more organisations through a membership with one role. Roles are ranked
`member` < `admin` < `owner` (`api/deps.py`, `ROLE_RANK`); each endpoint names the minimum role it needs.

| Action | Minimum role | Code |
| --- | --- | --- |
| Read sites, dashboards, members of the org | `member` | `api/deps.py`, `api/orgs.py` |
| Save personal filter views | `member` | `api/saved_filters.py` |
| Create, rotate, revoke SDK keys (also the dashboard's "rotate key") | `admin` | `api/keys.py`, `api/dashboard.py` |
| Change the policy, per-family overrides (session API, dashboard Policies and Blocked) | `admin` | `api/policies.py`, `api/dashboard.py`, `api/blocked.py` |
| Invite members, change roles, remove members (an owner cannot be removed) | `admin`, signed-in person | `api/orgs.py`, `api/dashboard_org.py` |
| Create management tokens | `admin`, signed-in person | `api/orgs.py`, `api/dashboard_org.py` |
| List, delete management tokens | `admin` | `api/orgs.py` |
| Read the audit log | `admin` | `api/orgs.py` |
| Update org settings | `admin` | `api/orgs.py` |
| Delete a site (incl. its analytics), purge a site's analytics | `owner` | `api/sites.py`, `api/admin.py` |
| Delete or export the organisation | `owner` (signed-in user, not a token) | `api/admin.py` |

The first sign-in of a new email address creates a personal organisation with that user as `owner`
(`api/auth.py`). Nobody joins an organisation without accepting an emailed invite: `POST /orgs/{org}/members`
creates an invite, it does not add anyone (`services/team.py`).

Every state-changing dashboard route declares its role with a `dash_role(...)` dependency or checks it in the
handler; `tests/test_route_roles.py` fails for a non-GET route on `dash_ctx`/`billing_ctx` that does neither.
A site's `status` (active / suspended by billing) is not writable through the API.

## Authentication

- **Email magic link**, signed with the server secret, valid 15 minutes, single use (`api/auth.py`, `config.py`).
  Only `POST /auth/verify` redeems a link; the old `GET /auth/callback?token=` hands the token to the
  dashboard's `/login/verify` without redeeming it. That page redeems at once only a link this browser asked
  for; any other link first shows whose account it opens (`POST /auth/verify/preview`) and waits for a click,
  so a link someone else sent cannot sign a person into a foreign account unnoticed (login CSRF).
- **GitHub OAuth**, only when configured; only a verified primary email is accepted. The round trip carries a
  random `state` and a PKCE (S256) verifier in a signed, HttpOnly, 10-minute cookie; the callback refuses a
  missing or different state before any code exchange (`api/auth.py`).
- **Session cookie**, signed (itsdangerous), `HttpOnly`, `SameSite=Lax`, `Path=/`, in production `Secure` with
  the `__Host-` prefix; it carries only a session id. Sessions live server-side (`user_sessions`, SHA-256 of the
  secret, 14-day expiry) and are checked on every request: logout revokes the session, `POST /auth/logout-all`
  revokes every session of the user, and a copied cookie stops working at once (`api/auth.py`,
  `services/sessions.py`).
- **CSRF:** every cookie-authenticated state-changing request needs a trusted `Origin` (when sent) and the
  session's `X-CSRF-Token` (`middleware.py`, global for all routes).
- **Rate limits** on sign-in (per IP and per email), the second factor (per user) and the API (per session and
  per management token), 429 with `Retry-After` (`services/ratelimit.py`).
- **TOTP two-factor authentication**, optional per user: RFC 6238 codes, ten one-time recovery codes (SHA-256),
  secret encrypted at rest; when enabled every sign-in path stops at the second factor (`api/mfa.py`). A code's
  time step and a recovery code are claimed with a conditional `UPDATE`, so two concurrent requests cannot both
  use one code. Besides 5 attempts per 5 minutes, 10 wrong codes in a day pause code sign-in for the rest of
  that day; the account gets an email (`mfa_locked`) and the audit log a `user.mfa_locked` row.
- **Email change** needs re-authentication: with TOTP a current code, without it a sign-in from the last 15
  minutes (the dashboard offers a link to the current address). Confirming the change ends every other session
  of the account (`api/account.py`).
- **Admin panel:** with `FENCEPOST_ADMIN_URL` set, `/admin/v1/*` and `/admin/auth/*` answer only requests from
  that origin (reads included; a request without `Origin` only when `Sec-Fetch-Site` is not cross-site), so a
  script on the product or the website cannot use an admin's cookie there (`admin/access.py`). Admins keep the
  product session; the admin API additionally needs a TOTP check on it no older than 8 hours. A separate admin
  cookie would add nothing here: both SPAs call the same control-plane origin, so the browser sends its cookies
  to `/admin/v1` either way, and the origin check is what separates them.
- **Default environment:** `FENCEPOST_ENVIRONMENT` defaults to `production`. Dev secrets, `dev_link` sign-in
  links in API responses, the API docs (`/docs`, `/openapi.json`), FakeStripe's hosted pages and webhooks,
  insecure cookies and the test fixtures exist only when a deployment says `dev` or `test` explicitly.
- **Org-wide requirement:** an owner who has TOTP can require it for every member (Settings → Organization,
  grace period none / 7 / 14 days). Members without TOTP are emailed; after the deadline the control plane
  refuses them (403 `org_mfa_required`) on every org-scoped call until they enrol, and the dashboard shows
  only the enrolment screen. Management tokens are unaffected. Turning it on or off, the grace period and
  the notification are in the audit log (`org.mfa_required`, `org.mfa_required_notified`,
  `org.mfa_not_required`); the members list shows each member's two-factor status.
- **Plan:** no SSO/SAML/OIDC.

## Machine credentials

| Credential | Format | Storage | Scope | Code |
| --- | --- | --- | --- | --- |
| SDK secret key | `fp_live_` / `fp_test_` + 32 random chars | SHA-256 hash + 12-char prefix | One site | `services/security.py`, `api/keys.py` |
| License JWT | HS256, 24 h, expiry required | Not stored (SDK memory; PHP: APCu or `0600` file) | One site | `services/decide/internal/license/license.go` |
| Management token | `fpm_` + 40 random chars | SHA-256 hash + 12-char prefix | One org, acts as `admin`, but never creates tokens or invites, promotes or removes people (403 `humans_only`) | `api/orgs.py`, `api/deps.py` |
| Public report share token | random | SHA-256 hash | One site's public report | `privacy.ts` ("Public bot report") |
| Internal token | shared secret | env var | decide → control internal API | `api/internal.py` |

Secrets are generated with Python's `secrets` module and shown exactly once. **Plan:** scoped management
tokens (read-only, policy, sites) instead of one admin-equivalent scope (TODO.md).

Webhook-style credentials: Stripe webhooks need the endpoint's signing secret (live) and are refused
altogether while billing runs offline outside dev/test; FakeStripe signs its own (dev/test) events with a
secret derived from `FENCEPOST_SECRET_KEY`, never a published constant (`services/billing.py`,
`services/fake_stripe.py`). `/metrics` needs `FENCEPOST_METRICS_TOKEN` (constant-time compare) outside
dev/test.

## Key rotation with overlap

`POST /sites/{site}/keys/{key}/rotate` creates a new key and sets the old key to expire after
`key_rotation_overlap_hours` (default **24 h**, `config.py`), so deployments can roll without downtime. Revoking a
key sets its expiry to now; expired keys are rejected by the entitlements check (`api/internal.py`). The key
records `last_seen_at` and `last_seen_host`, so a leaked key used from an unexpected host is visible.

Management tokens expire: 90 days by default, or a chosen date, or "never" when asked for explicitly; expiry is
checked on every request and `last_used_at` is recorded (`api/deps.py`, `api/orgs.py`). Tokens created before
expiry existed never expire. There is no rotation endpoint; they are deleted and recreated.

## Audit log

Two-step confirmations (site purge, org/user deletion, data-subject deletions) use a signed token that works
once (its nonce is stored on use; a refused action releases it), valid 10 minutes (`services/dataops.py`).

Security-relevant changes are recorded per organisation with actor (user email or `mgmt-token:<org>`), action,
target, diff and timestamp (`services/security.py`, `audit()`). Examples: `org.created`, `org.updated`,
`member.invited`, `member.removed`, `api_key.created`, `api_key.rotated`, `api_key.revoked`,
`mgmt_token.created`, `mgmt_token.deleted`, `site.deleted`. Admins read it at `GET /orgs/{org}/audit` (up to 500
entries per call).

The audit log is stored in the same Postgres database as the data it describes and can be altered by anyone with
database access. It is kept 24 months; the daily job deletes older rows (`services/jobs.py`,
`AUDIT_RETENTION_DAYS`). **Plan:** tamper-evident export.

## Retention of account data

| Data | Kept | Code |
| --- | --- | --- |
| Sessions (`user_sessions`) | until 30 days after they expired or were revoked; only a browser/OS label (e.g. `Chrome|macOS`) and the /24 or /48 network are stored, never the raw User-Agent | `services/sessions.py` (`purge_ended`, daily job) |
| Sign-in link and confirmation nonces | 15 minutes after use | `services/accounts.py`, `services/dataops.py` |
| Org audit log | 24 months | `services/jobs.py` |
| Legal consents (`legal_consents`: version, time, IP prefix, User-Agent hash) | as long as the account exists, as proof of consent; **Policy:** delete 3 years after the account is deleted (not automated yet) | `services/accounts.py` |

## Staff access to production (Policy)

- Production access (servers, databases, hosting console, Stripe, email provider) is limited to named people who
  need it, each with an individual account and MFA at the provider.
- No shared accounts; credentials live in a password manager, not in the repository.
- Access is reviewed every quarter and removed on the day someone leaves.
- Customer data is accessed only to operate the service, to answer a support request, or on the customer's
  instruction.

These are policies. None of them is enforced by code in this repository, and none has been audited yet.
