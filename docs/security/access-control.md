# Access control

How customers and Fencepost staff get access to data, from `apps/control/src/fencepost_control/`. Items marked
**Policy** are commitments not enforced by code; **Plan** items do not exist yet.

## Customer access: roles

Every dashboard user belongs to one or more organisations through a membership with one role. Roles are ranked
`member` < `admin` < `owner` (`api/deps.py`, `ROLE_RANK`); each endpoint names the minimum role it needs.

| Action | Minimum role | Code |
| --- | --- | --- |
| Read sites, dashboards, members of the org | `member` | `api/deps.py`, `api/orgs.py` |
| Create, rotate, revoke SDK keys | `admin` | `api/keys.py` |
| Invite or remove members (an owner cannot be removed) | `admin` | `api/orgs.py` |
| Create, list, delete management tokens | `admin` | `api/orgs.py` |
| Read the audit log | `admin` | `api/orgs.py` |
| Update org settings | `admin` | `api/orgs.py` |
| Delete a site (incl. its analytics), purge a site's analytics | `owner` | `api/sites.py`, `api/admin.py` |
| Delete or export the organisation | `owner` (signed-in user, not a token) | `api/admin.py` |

The first sign-in of a new email address creates a personal organisation with that user as `owner`
(`api/auth.py`).

## Authentication

- **Email magic link**, signed with the server secret, valid 15 minutes (`api/auth.py`, `config.py`).
- **GitHub OAuth**, only when configured; only a verified primary email is accepted (`api/auth.py`).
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
  secret encrypted at rest; when enabled every sign-in path stops at the second factor (`api/mfa.py`).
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
| Management token | `fpm_` + 40 random chars | SHA-256 hash + 12-char prefix | One org, acts as `admin` | `api/orgs.py`, `api/deps.py` |
| Public report share token | random | SHA-256 hash | One site's public report | `privacy.ts` ("Public bot report") |
| Internal token | shared secret | env var | decide → control internal API | `api/internal.py` |

Secrets are generated with Python's `secrets` module and shown exactly once.

## Key rotation with overlap

`POST /sites/{site}/keys/{key}/rotate` creates a new key and sets the old key to expire after
`key_rotation_overlap_hours` (default **24 h**, `config.py`), so deployments can roll without downtime. Revoking a
key sets its expiry to now; expired keys are rejected by the entitlements check (`api/internal.py`). The key
records `last_seen_at` and `last_seen_host`, so a leaked key used from an unexpected host is visible.

Management tokens expire: 90 days by default, or a chosen date, or "never" when asked for explicitly; expiry is
checked on every request and `last_used_at` is recorded (`api/deps.py`, `api/orgs.py`). Tokens created before
expiry existed never expire. There is no rotation endpoint; they are deleted and recreated.

## Audit log

Security-relevant changes are recorded per organisation with actor (user email or `mgmt-token:<org>`), action,
target, diff and timestamp (`services/security.py`, `audit()`). Examples: `org.created`, `org.updated`,
`member.invited`, `member.removed`, `api_key.created`, `api_key.rotated`, `api_key.revoked`,
`mgmt_token.created`, `mgmt_token.deleted`, `site.deleted`. Admins read it at `GET /orgs/{org}/audit` (up to 500
entries per call).

The audit log is stored in the same Postgres database as the data it describes and can be altered by anyone with
database access. **Plan:** retention period and tamper-evident export.

## Staff access to production (Policy)

- Production access (servers, databases, hosting console, Stripe, email provider) is limited to named people who
  need it, each with an individual account and MFA at the provider.
- No shared accounts; credentials live in a password manager, not in the repository.
- Access is reviewed every quarter and removed on the day someone leaves.
- Customer data is accessed only to operate the service, to answer a support request, or on the customer's
  instruction.

These are policies. None of them is enforced by code in this repository, and none has been audited yet.
