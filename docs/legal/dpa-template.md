# Data Processing Agreement (template)

> **Template — not legal advice. Have it reviewed by a lawyer (e.g. an Austrian IT-law firm, per the build plan) before use.**
>
> This draft was written by the engineering team from the source code in this repository. Every technical
> statement in Annex II is traceable to a file path given next to it. Anything that is not implemented in code
> today, or that depends on how production is deployed, is marked **[to be confirmed before signing]**. Do not
> sign or publish this document while any such marker is left unresolved.

> **Hinweis (Deutsch):** Für Kundinnen und Kunden im DACH-Raum ist eine deutsche Fassung dieses
> Auftragsverarbeitungsvertrags (AVV nach Art. 28 DSGVO) vorzubereiten und von derselben Kanzlei prüfen zu lassen.
> Bis dahin ist diese englische Vorlage maßgeblich; bei Abweichungen ist festzulegen, welche Sprachfassung gilt.

---

**between**

**[Customer name]**, [legal form], [registered address], [company register number]
(the **"Controller"**)

**and**

**[Fencepost operator legal name]** (an Austrian GmbH or e.U., per the build plan), [registered address],
[company register number]
(the **"Processor"**, providing the service known as "Fencepost")

each a **"Party"**, together the **"Parties"**.

This Data Processing Agreement (**"DPA"**) forms part of the [Terms of Service / Main Agreement] dated [date]
(the **"Main Agreement"**). If this DPA and the Main Agreement conflict on the processing of personal data, this
DPA prevails.

Terms such as "personal data", "processing", "controller", "processor", "data subject", "personal data breach" and
"supervisory authority" have the meaning given in Regulation (EU) 2016/679 (**"GDPR"**).

---

## 1. Subject matter and duration

1.1 **Subject matter.** The Processor provides the Controller with a hosted AI-scraper filtering service. A
software development kit (**"SDK"**) installed by the Controller in its own web application sends request
metadata to the Processor's decision API, which returns a verdict (allow, limit, cache, tarpit or block) that the
SDK enforces, and a sampled stream of request events for the Controller's analytics dashboard. In doing so the
Processor processes personal data on behalf of the Controller.

1.2 **Duration.** This DPA applies for as long as the Processor processes personal data on behalf of the
Controller under the Main Agreement, and ends automatically when that processing ends (see Section 11 for
deletion and return).

## 2. Nature and purpose of processing

2.1 **Nature.** Collection (receipt from the SDK), automated analysis and scoring, short-lived storage of
counters, pseudonymisation and truncation at ingest, storage of reduced event rows, aggregation, display in the
dashboard, and deletion by expiry.

2.2 **Purpose.** Solely to:

- (a) classify requests to the Controller's websites and APIs as human or automated traffic and identify the
  operator of declared crawlers (detection);
- (b) apply the Controller's configured policy and return a verdict to the SDK (enforcement);
- (c) provide the Controller with analytics, alerts and reports about automated traffic to its sites;
- (d) protect the Processor's service and its customers through shared reputation that uses only aggregated
  scores per network identifier (IP prefix, ASN, TLS fingerprint), never another customer's raw traffic.

2.3 The Processor does not use the personal data for any other purpose, in particular not for advertising, not
for building profiles of individual visitors, and not for training machine-learning models for third parties.
**[to be confirmed before signing: whether purpose (d) is acceptable to the Controller as processing "on
behalf of" the Controller, or must be described as a separate purpose of the Processor — legal question for the
reviewing lawyer.]**

## 3. Categories of data subjects

- Visitors (human or automated) of the Controller's websites and APIs on routes where the Controller has enabled
  the SDK.
- The Controller's own users of the Fencepost dashboard (employees or contractors who sign in).

## 4. Categories of personal data

4.1 **Per request, sent by the SDK to the decision API** (`POST /v1/decide`; see `packages/sdk-*/README.md`,
"The six behaviours"): client IP address, User-Agent, a small ordered set of request headers (`accept`,
`accept-language`, `accept-encoding`, `referer`, `sec-fetch-*`), request path (without query string), HTTP
method, and, when present, the Fencepost challenge token. For requests signed with Web Bot Auth only: the
signature headers, the `Host` and the query string. No request or response bodies, no cookies other than the
Fencepost token, and no authorisation headers are sent.

4.2 **Event rows stored for analytics** (`infra/clickhouse/001_events.sql`, `002_referer.sql`, `005_charged.sql`;
mapping in `services/decide/internal/events/normalize.go`): timestamp, site id, request id, route (path without
query or fragment), method, bot family, verified flag, score, verdict, mode, **IP network prefix** (/24 for IPv4,
/48 for IPv6 — never the full address), **User-Agent hash** (first 8 bytes of SHA-256 — never the string),
referer host (host only, cross-site only), sample weight, fast-path flag, charged flag.

4.3 **Short-lived detection state** (`services/decide/internal/ratelimit`, `internal/behaviour`, `internal/ja4`):
per-IP request counters (expire after 2 minutes), per-site-and-IP behaviour counters (expire after 10 minutes;
a honeypot flag after 1 hour), per-TLS-fingerprint counters (expire after 10 minutes). Shared reputation scores per
IP prefix and TLS fingerprint (expire after 6 hours; `services/scorer`).

4.4 **Pay-per-crawl ledger (beta)** (`infra/clickhouse/004_crawl_ledger.sql`, `007_crawl_receipts.sql`): timestamp,
site, request id, route, crawler family, verified flag, Web Bot Auth signed flag, mode, outcome, price, currency, and
for billable requests a random receipt id. No IP address and no User-Agent.

4.5 **Dashboard users** (`apps/control/src/fencepost_control/models/__init__.py`): email address, organisation
membership and role, audit-log entries naming the user's email as actor, session cookie and server-side session
records (browser user agent, timestamps), optional TOTP secret (encrypted) and hashed recovery codes.

4.6 **Special categories.** The service is not designed to process special categories of personal data
(Art. 9 GDPR). The request path can in theory reveal such information (e.g. a URL naming a health topic); the
Controller decides on which routes the SDK runs.

## 5. Instructions of the Controller

5.1 The Processor processes personal data only on documented instructions from the Controller, including with
regard to transfers to a third country, unless required to do so by Union or Member State law; in that case the
Processor informs the Controller before processing, unless that law prohibits it.

5.2 The Main Agreement, this DPA, and the Controller's configuration of the service (sites, routes, policies,
modes, alert destinations, public report shares, and SDK settings) constitute the Controller's complete
instructions. Additional instructions must be in writing (email suffices) and are subject to the Main Agreement.

5.3 The Processor informs the Controller immediately if, in its opinion, an instruction infringes the GDPR or
other data protection law.

## 6. Confidentiality

6.1 The Processor ensures that persons authorised to process the personal data have committed themselves to
confidentiality or are under an appropriate statutory obligation of confidentiality.
**[to be confirmed before signing: written confidentiality undertakings for all staff and contractors with
production access are not yet in place — see `docs/security/gap-analysis.md`.]**

6.2 The Processor's service is multi-tenant. The Processor keeps each Controller's data logically separated
(see Annex II, "Tenant isolation").

## 7. Security of processing (Art. 32 GDPR)

7.1 The Processor implements the technical and organisational measures described in **Annex II**. The Controller
has reviewed them and agrees that, taking into account the state of the art, the costs of implementation and the
nature, scope, context and purposes of processing, they provide a level of security appropriate to the risk.

7.2 The Processor may update the measures as long as the overall level of security is not reduced. Material
changes are notified to the Controller [by email / in the changelog].

## 8. Sub-processors

8.1 The Controller gives general written authorisation for the Processor to engage the sub-processors listed in
**Annex III**.

8.2 The Processor informs the Controller of any intended addition or replacement of a sub-processor at least
**[30] days** in advance [by email / by updating a published sub-processor list that the Controller can subscribe
to]. The Controller may object on reasonable data-protection grounds within that period. If the Parties cannot
resolve the objection, the Controller may terminate the affected part of the service.

8.3 The Processor imposes on each sub-processor, by contract, data protection obligations that offer at least the
same level of protection as this DPA, and remains liable to the Controller for the sub-processor's performance.

## 9. International transfers

9.1 The Processor's intended set-up is to host and process personal data in the European Union (Hetzner,
Germany/Finland) by default, with an optional US point of presence that the Controller must enable explicitly.

9.2 **[to be confirmed before signing: data residency is not enforced by the software yet.]** Organisations have a
`region` field and sites a `data_region` field (both default to `eu`), but no component reads them to route or
store data: there is one decision API, one events table and one reputation store
(`apps/dashboard/src/lib/docs/pages/privacy.ts`, "Where data lives"). Where personal data physically lives is
therefore wherever that single production deployment runs. Region routing is being built; until it exists and
production hosting is confirmed in the EU, this Section 9 must not be relied on.

9.3 Any transfer to a third country is made only in accordance with Chapter V GDPR, in particular on the basis of
an adequacy decision (including the EU-US Data Privacy Framework where the recipient is certified) or the Standard
Contractual Clauses (Commission Implementing Decision (EU) 2021/914). **[to be confirmed before signing: transfer
mechanism per sub-processor in Annex III.]**

## 10. Assistance to the Controller

10.1 **Data-subject requests.** Taking into account the nature of the processing, the Processor assists the
Controller by appropriate technical and organisational measures in responding to requests from data subjects
(Arts. 12–22 GDPR). The Processor forwards to the Controller without undue delay any request it receives directly
and does not respond itself except on the Controller's instruction.

Note for the Controller: stored event rows hold only an IP prefix and a User-Agent hash, so a request about an
individual visitor can usually not be matched to specific rows (Art. 11 GDPR). Raw request events expire after
30 days in any case. The Controller's owners can search and delete the rows of one /24 (IPv4) or /48 (IPv6)
network themselves (Settings → Data-subject requests): a dry-run count per site in its own data region, a typed
confirmation, and a downloadable confirmation of what was deleted. Whole sites can be purged (Section 11.2).

10.2 **Personal data breaches.** The Processor notifies the Controller without undue delay, and in any event
within **[48] hours** after becoming aware of a personal data breach affecting the Controller's data, so that the
Controller can meet its own 72-hour deadline under Art. 33 GDPR. The notification contains, as far as known, the
information listed in Art. 33(3) GDPR, and is supplemented as further information becomes available. The process is
described in `docs/security/incident-response.md`.

10.3 **Other assistance.** The Processor assists the Controller, taking into account the nature of processing and
the information available to it, with data protection impact assessments and prior consultations (Arts. 35–36
GDPR), in particular by providing the information in this DPA and in `docs/security/`.

## 11. Deletion and return at the end of processing

11.1 At the end of the provision of services, the Processor deletes all personal data processed on behalf of the
Controller, unless Union or Member State law requires storage. At the Controller's choice, before deletion, the
Processor returns the data by an export of the organisation's records: every control-plane record of the
organisation (sites, policies, members, alert rules, audit log …) as JSON or a ZIP of JSON files, optionally with
daily request counts per site, bot family and verdict from the analytics store (`GET /api/v1/orgs/{org}/export`,
owner role, or the operator CLI `fencepost-control admin export-org`;
`apps/control/src/fencepost_control/services/dataops.py`). Human-only request rows can additionally be exported
as CSV/JSON for the last 30 days (`apps/control/src/fencepost_control/api/export.py`).
**[to be confirmed before signing: raw event rows of automated traffic are not part of the export; agree whether
the aggregate counts suffice.]**

11.2 How deletion happens today, from the code:

- Raw request events are deleted automatically by a ClickHouse TTL **30 days** after the request
  (`infra/clickhouse/001_events.sql`).
- The hourly rollup (counts per site, family and verdict; no IP, no User-Agent) is kept for **13 months**
  (`infra/clickhouse/001_events.sql`).
- Pay-per-crawl ledger rows (no IP, no User-Agent) are kept for **400 days** (`infra/clickhouse/004_crawl_ledger.sql`).
- Short-lived detection state expires within minutes to 6 hours (Section 4.3).
- Deleting a site (owner role, dashboard or API) deletes the site's control-plane records and its rows in the
  analytics store of the site's own data region — raw events, the hourly rollup, the pay-per-crawl ledger and
  ML features (`apps/control/src/fencepost_control/services/dataops.py`). The analytics rows are removed by
  ClickHouse mutations that run in the background, normally within minutes. The same purge can be run for the
  analytics alone while keeping the site.
- Deleting the organisation (owner role, two-step confirmation; or the operator CLI) purges every site as above,
  cancels the subscription, and deletes the organisation's control-plane records including members, keys,
  tokens and its audit log. A user can delete their own account (`POST /api/v1/account/delete`); their email is
  then replaced by a pseudonym in the audit logs of organisations that remain.
- **[to be confirmed before signing: billing records held by the payment provider (Stripe) follow Stripe's own
  retention; Fencepost only cancels the subscription.]**
- **[to be confirmed before signing: backup retention — no backups are configured in the repository yet; the
  retention period of production backups must be added here once they exist.]**

11.3 The Processor confirms the deletion in writing on request.

## 12. Audits and information

12.1 The Processor makes available to the Controller all information necessary to demonstrate compliance with
Art. 28 GDPR, in particular this DPA, Annex II and the security documents in `docs/security/`.

12.2 The Processor allows for and contributes to audits, including inspections, conducted by the Controller or an
auditor mandated by the Controller who is bound by confidentiality. Audits take place at most once per year (unless
a breach or a supervisory authority requires otherwise), with at least [30] days' notice, during business hours and
without disproportionately disrupting the Processor's operations. Each Party bears its own costs
**[to be confirmed before signing: cost allocation]**.

12.3 The Processor holds no third-party security certification (e.g. ISO 27001, SOC 2) at the date of this DPA.

## 13. Liability and miscellaneous

13.1 Liability is governed by the Main Agreement and Art. 82 GDPR.
13.2 Changes to this DPA require written form.
13.3 If a provision is invalid, the rest remains in force.
13.4 This DPA is governed by the law that governs the Main Agreement [Austrian law; place of jurisdiction: Vienna].

---

**Signatures**

| Controller | Processor |
| --- | --- |
| [Name, title] | [Name, title] |
| [Place, date] | [Place, date] |
| | |

---

## Annex I — Description of the processing

| Item | Description |
| --- | --- |
| Controller | [Customer name], contact: [Customer DPO / privacy contact, email] |
| Processor | [Fencepost operator legal name], contact: [privacy@… — to be set up] |
| Data subjects | Section 3 |
| Personal data | Section 4 |
| Special categories | None intended (Section 4.6) |
| Nature and purpose | Section 2 |
| Frequency | Continuous, per request on routes where the SDK is enabled |
| Retention | Section 11.2 |
| Sub-processors | Annex III |

## Annex II — Technical and organisational measures (Art. 32 GDPR)

Each measure names the file that implements it. Measures not yet implemented in code, or that depend on the
production deployment, are marked **[to be confirmed before signing]**.

### A. Data minimisation and pseudonymisation

| Measure | Implemented in |
| --- | --- |
| The SDK sends metadata only: no request or response bodies, no cookies other than the Fencepost token, no authorisation headers. Unsigned requests send the path without query string. | `packages/sdk-*/README.md` ("extract", "Web Bot Auth") |
| The raw IP address is reduced to its /24 (IPv4) or /48 (IPv6) network prefix **before** the event row is queued; the address itself is dropped. | `services/decide/internal/events/normalize.go` |
| The User-Agent is replaced by the first 8 bytes of its SHA-256 hash; the string is dropped. | `services/decide/internal/events/normalize.go` |
| Every other field an SDK sends that has no column is discarded. | `services/decide/internal/events/normalize.go`, `services/decide/README.md` |
| The Referer is reduced to its host, only for cross-site referrals, and re-sanitised server-side even if a producer sends a full URL. | SDKs; `normalize.go` (`RefererHost`) |
| Event sampling: one plain allow in ten is stored. | SDKs ("report") |
| The pay-per-crawl ledger stores no IP and no User-Agent. | `infra/clickhouse/004_crawl_ledger.sql` |
| Shared reputation uses only aggregated scores per IP prefix, ASN and TLS fingerprint, decaying with a ~2 h half-life and expiring after 6 h. | `services/scorer`; `privacy.ts` ("Shared reputation") |
| No cookies on visitors unless the Controller enables the client challenge; then one strictly necessary token bound to the visitor's network prefix, valid 30 minutes. | `services/decide/internal/challenge`, `services/decide/README.md` |

### B. Storage limitation

| Measure | Implemented in |
| --- | --- |
| Raw events: ClickHouse TTL of 30 days. | `infra/clickhouse/001_events.sql` |
| Hourly rollup without personal data: 13 months. | `infra/clickhouse/001_events.sql` |
| Pay-per-crawl ledger: 400 days. | `infra/clickhouse/004_crawl_ledger.sql` |
| Detection counters in Redis/memory expire after 2 min to 1 h. | `services/decide/internal/ratelimit`, `behaviour`, `ja4` |

### C. Tenant isolation and access control

| Measure | Implemented in |
| --- | --- |
| **Site pinning:** every event is stored under the site of the license that posted it; the decision API overwrites any `site_id` the row claims, so one site's key cannot write into another site's analytics. | `services/decide/internal/events/normalize.go` |
| Dashboard and API access is checked per organisation on every request; roles `owner`, `admin`, `member` with increasing rights (e.g. keys and members need `admin`, deleting a site needs `owner`). | `apps/control/src/fencepost_control/api/deps.py` |
| Management API tokens are scoped to one organisation and act with `admin` rights there only. | `apps/control/src/fencepost_control/api/deps.py` |
| Shared reputation never exposes one customer's traffic to another (aggregate scores only). | `services/scorer` |

### D. Authentication and secrets

| Measure | Implemented in |
| --- | --- |
| SDK secret keys (`fp_live_…`/`fp_test_…`, 32 random characters), management tokens (`fpm_…`, 40 random characters) and public-report share tokens are stored only as **SHA-256 hashes**; the secret is shown exactly once. Lists show a 12-character prefix only. | `apps/control/src/fencepost_control/services/security.py`, `api/keys.py`, `api/orgs.py` |
| Key rotation with an overlap window (default 24 h) so the old key keeps working while deployments roll; immediate revocation. | `apps/control/src/fencepost_control/api/keys.py`, `config.py` |
| SDKs exchange the secret key for a 24-hour HS256-signed license JWT; the decision API accepts only HS256 and requires an expiry. | `services/decide/internal/license/license.go` |
| Dashboard sign-in by single-use email link (valid 15 minutes) or GitHub OAuth (verified primary email only), optionally with a TOTP second factor; server-side sessions (14-day lifetime, revoked at logout or "log out everywhere") behind a signed `HttpOnly`, `SameSite=Lax` cookie, `Secure` and `__Host-` in production; CSRF token on every state-changing request; rate limits on sign-in and on the API. | `apps/control/src/fencepost_control/api/auth.py`, `api/mfa.py`, `services/sessions.py`, `middleware.py`, `services/ratelimit.py` |
| Management tokens expire (90 days by default) and are checked on every request. | `apps/control/src/fencepost_control/api/deps.py` |
| Internal calls between decision API and control plane carry a shared internal token. | `apps/control/src/fencepost_control/api/internal.py` |
| The PHP SDK's license cache file is written with mode `0600` in a `0700` directory and never contains the secret key. | `packages/sdk-php/src/Store/FileStore.php` |
| **[to be confirmed before signing]** Production secrets (`FENCEPOST_SECRET_KEY`, `FENCEPOST_JWT_SECRET`, `FENCEPOST_INTERNAL_TOKEN`) are set to strong random values. The code ships development defaults and refuses to start with them unless `FENCEPOST_ENVIRONMENT` is `dev` or `test`. | `apps/control/src/fencepost_control/config.py`, `services/decide/cmd/decide/main.go` |

### E. Accountability

| Measure | Implemented in |
| --- | --- |
| Audit log per organisation of security-relevant changes (organisation created/updated, member invited/removed, API key created/rotated/revoked, management token created/deleted, site deleted or purged, MFA enabled/disabled, data exported, and others), with actor, target and diff; readable by admins. | `apps/control/src/fencepost_control/services/security.py` (`audit`), `api/orgs.py` (`/audit`) |
| Public bot report is off by default, publishes only rounded aggregates, and is revocable at once. | `apps/control/src/fencepost_control/services/report.py`; `privacy.ts` |

### F. Encryption

| Measure | Status |
| --- | --- |
| Encryption in transit between SDK and decision API: SDKs default to `https://api.fencepost.dev`. | SDK READMEs (`api_url`/`apiUrl` default) |
| **[to be confirmed before signing]** TLS termination in production: the services themselves listen on plain HTTP (the lab's nginx listens on port 80); in production TLS terminates at [reverse proxy / load balancer], to be configured. | `sim/nginx.conf`, `services/decide/README.md` |
| **[to be confirmed before signing]** Encryption at rest of Postgres, ClickHouse, Redis and backups (e.g. encrypted volumes at the hosting provider). Not configured in the repository. | — |
| **[to be confirmed before signing]** Encryption of internal traffic (decide ↔ control plane, ↔ ClickHouse, ↔ Redis, ↔ Kafka). Not configured in the repository. | — |

### G. Availability and resilience

| Measure | Implemented in |
| --- | --- |
| Fail-open design: SDK errors, timeouts (25 ms) and outages of the decision API turn into "allow"; the Controller's site stays available. | SDK READMEs ("Fail-open guarantees"); `services/decide/README.md` |
| Health endpoint and public status page. | `services/decide` (`/healthz`), `apps/dashboard/src/routes/(marketing)/status` |
| **[to be confirmed before signing]** Backups of Postgres (control-plane data) with tested restore; production monitoring and alerting. | — (see `docs/security/business-continuity.md`) |

### H. Organisational measures

| Measure | Status |
| --- | --- |
| Security documentation, incident-response and vulnerability-management processes. | `docs/security/` (process templates) |
| Automated tests for every component in CI on every change. | `.github/workflows/ci.yml` |
| **[to be confirmed before signing]** Confidentiality undertakings, security training, background checks, access reviews, a named data-protection contact. | `docs/security/gap-analysis.md` |

## Annex III — Sub-processors

All entries below are **intended, confirm before signing**: they come from the build plan
(`docs/build-plan.txt`, "Legal and GDPR" and the hosting table), not from a signed contract. The integrations named
"in code" exist in the repository but may not be switched on in production.

| Sub-processor | Purpose | Data | Location | Status |
| --- | --- | --- | --- | --- |
| Hetzner Online GmbH | Core hosting (control plane, decision API, ClickHouse, Redis, Redpanda, object storage) | All data in Section 4 | Germany / Finland (EU) | intended, confirm before signing |
| Fly.io, Inc. | Regional points of presence for the decision API | Per-request data (Section 4.1), short-lived state (4.3) | [regions to be confirmed]; US only if the Controller opts in | intended, confirm before signing |
| Stripe Payments Europe, Ltd. | Billing and metered usage | Billing contact email, organisation id, usage counts; no visitor data | [EU / US — to be confirmed] | intended, confirm before signing (integration in code: `apps/control/.../services/billing.py`) |
| Resend (or Postmark) | Transactional email: sign-in links, invitations, alerts, weekly digest | Dashboard user email addresses, alert contents (aggregate traffic figures) | [US — to be confirmed] | intended, confirm before signing (Resend adapter in code: `apps/control/.../services/emailer.py`) |
| Slack (only if the Controller configures a Slack destination) | Alert delivery chosen by the Controller | Alert contents | US | Controller's own choice; [to be confirmed whether this counts as a sub-processor] |
