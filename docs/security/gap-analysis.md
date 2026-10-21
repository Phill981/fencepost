# SOC 2 gap analysis

An honest list of what is **not** in place for a real SOC 2 (Type I, let alone Type II) examination. Fencepost
does not claim SOC 2 compliance or any certification. The controls that *do* exist are described, with file
paths, in [security-overview.md](security-overview.md) and [access-control.md](access-control.md).

Status: ✗ missing · ◐ partial · ✓ in place (for contrast only).

## Governance and policies (CC1, CC2, CC5)

| Item | Status | Notes |
| --- | --- | --- |
| Written security policies (information security, acceptable use, access control, change management, data retention, vendor management) **signed off** by management | ✗ | `docs/security/` holds process templates, not approved policies |
| Annual policy review and staff acknowledgement | ✗ | |
| Named security and privacy owners; a security@ and privacy@ mailbox | ✗ | Placeholders in the docs |
| Organisation chart, roles and responsibilities | ✗ | Operating legal entity not yet registered (build plan) |
| Risk assessment (documented, reviewed yearly) | ◐ | The build plan has a risk table; no formal risk register |

## People (CC1)

| Item | Status | Notes |
| --- | --- | --- |
| Background checks for staff with production access | ✗ | |
| Confidentiality agreements for staff and contractors | ✗ | Needed for DPA Section 6.1 |
| Security awareness training | ✗ | |
| Onboarding / offboarding checklist | ✗ | |

## Access control (CC6)

| Item | Status | Notes |
| --- | --- | --- |
| Role-based access in the product | ✓ | `owner` / `admin` / `member`, `apps/control/.../api/deps.py` |
| Hashed API keys and tokens, rotation with overlap, revocation | ✓ | `api/keys.py`, `services/security.py` |
| Audit log of customer-side changes | ✓ | `services/security.py`, `api/orgs.py` |
| MFA / SSO for dashboard users | ◐ | TOTP per user (`api/mfa.py`), org-wide requirement with grace period (`services/org_mfa.py`); no SSO |
| Session revocation, management-token expiry | ✓ | `services/sessions.py`, `api/deps.py` |
| Rate limiting on sign-in endpoints | ✓ | `services/ratelimit.py` (Redis or per-process) |
| CSRF protection for cookie sessions | ✓ | `middleware.py` |
| Production refuses default secrets | ✓ | Control plane: defaults to `production`, refuses the shipped secrets, open metrics, FakeStripe webhooks and missing billing config at startup (`main.py`, `services/billing.py`); `decide` assumes production when `CONTROL_URL` is set |
| Least privilege for machine credentials | ◐ | Management tokens cannot create tokens or change people; no scopes yet (TODO) |
| Login CSRF / OAuth state, re-authentication for account changes | ✓ | GitHub state + PKCE, sign-in link confirm step, email change needs TOTP or a fresh sign-in (`api/auth.py`, `api/account.py`) |
| Security headers on control-plane responses | ✓ | `middleware.py` (`SecurityHeadersMiddleware`) |
| Revocation of issued license tokens | ◐ | Key-hash re-check every 5 min (`decide` `license/revoke.go`); fail open while the control plane is down |
| Threat model for cross-tenant paths (reputation, events, Web Bot Auth) | ◐ | [threat-model.md](threat-model.md); sybil tenants remain a residual risk for shared reputation |
| MFA on all provider consoles (hosting, Stripe, email, GitHub), quarterly access reviews | ✗ | Policy written in `access-control.md`, not evidenced |
| Tamper-evident, retained audit log; logging of staff access to production | ◐ | Org audit log kept 24 months, sessions purged 30 days after they end (`services/jobs.py`); not tamper-evident; staff access not logged |

## System operations and monitoring (CC7)

| Item | Status | Notes |
| --- | --- | --- |
| Production monitoring, alerting and on-call | ✗ | Health endpoint, `/metrics`, tracing exist; nothing watches them |
| Centralised log aggregation with retention | ✗ | |
| Intrusion detection / anomaly alerting on infrastructure | ✗ | Product-level key-leak signal (`last_seen_host`) only |
| Incident response plan | ◐ | Template in `incident-response.md`; never exercised |
| Status page | ◐ | Exists, but shares the dashboard's hosting |

## Change management (CC8)

| Item | Status | Notes |
| --- | --- | --- |
| CI on every change, lockfiles | ✓ | `.github/workflows/ci.yml` |
| Branch protection / required review before merge | ✗ | Not verifiable from the repository |
| Documented deployment process with rollback | ✗ | No production deployment configuration in the repository |
| Infrastructure as code for production | ✗ | Only the lab (`sim/docker-compose.yml`) and dev compose |

## Vulnerability management (CC7)

| Item | Status | Notes |
| --- | --- | --- |
| Automated dependency updates | ✓ | `.github/dependabot.yml`: monthly grouped PRs for GitHub Actions, npm, uv, Go modules, Docker base images and the Coolify compose file; security updates to be switched on in the repository settings |
| Dependency and container vulnerability scanning | ◐ | pip-audit, pnpm audit, govulncheck, bundler-audit, composer audit, Trivy image scan in CI (PR/manual runs only) |
| CI supply chain | ✓ | `permissions: contents: read` in `ci.yml`; every third-party action pinned to a commit SHA (`ci.yml`, `images.yml`) |
| External penetration test | ✗ | Planned before general availability |
| Published responsible-disclosure policy / `security.txt` | ✗ | Text drafted in `vulnerability-management.md` |

## Availability (A1)

| Item | Status | Notes |
| --- | --- | --- |
| Fail-open design | ✓ | All SDKs and `decide` |
| Backups with tested restores | ✗ | See `business-continuity.md` |
| Defined RTO / RPO | ✗ | Targets drafted, not agreed |
| Redundancy (more than one decide instance / region) | ✗ | Single deployment; planned Fly.io PoPs |
| Disaster-recovery test | ✗ | |

## Confidentiality and encryption (C1)

| Item | Status | Notes |
| --- | --- | --- |
| TLS for public endpoints | ◐ | SDKs default to `https://`; TLS termination not configured in the repository |
| Encryption of internal traffic | ✗ | |
| Encryption at rest (databases, backups) | ✗ | To come from hosting provider volumes |
| Secrets management (vault or provider secret store) | ✗ | Environment variables |

## Privacy (P-series) and vendors (CC9)

| Item | Status | Notes |
| --- | --- | --- |
| Data minimisation at ingest (IP prefix, UA hash, Referer host) | ✓ | `services/decide/internal/events/normalize.go` |
| Retention by TTL (30 days raw) | ✓ | `infra/clickhouse/001_events.sql` |
| Data residency enforcement (EU by default) | ✗ | `region` / `data_region` fields exist but are not read; being built |
| DPA | ◐ | Template in `docs/legal/dpa-template.md`; needs legal review |
| Sub-processor list with signed DPAs | ✗ | Intended vendors listed; no contracts reviewed |
| Vendor security reviews (annual) | ✗ | |
| Data-subject request and deletion tooling (purge by site, export, account deletion) | ◐ | Site purge, org/user deletion, org export (API + CLI, `services/dataops.py`); search/delete of event rows by /24 or /48 with receipt (owner + admin panel, `services/dsr.py`); backups not covered |
| Records of processing activities (Art. 30) | ✗ | |

## Suggested order

1. Production basics: refuse default secrets, TLS, backups with a restore test, monitoring and alerting.
2. Legal: register the entity, lawyer-reviewed DPA, sub-processor contracts, security@ / privacy@ mailboxes.
3. Data residency enforcement and deletion tooling.
4. Policies signed off, confidentiality agreements, access reviews, dependency scanning.
5. External penetration test.
6. Only then consider a SOC 2 Type I readiness assessment with an auditor.
