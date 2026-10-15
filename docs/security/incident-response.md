# Incident response (process template)

This is a **Policy** document: a process to follow, not something the code enforces. Fill in the bracketed
placeholders before relying on it.

## Scope

A security incident is any event that threatens the confidentiality, integrity or availability of Fencepost or of
customer data: a leaked secret, unauthorised access, a vulnerability being exploited, data sent to the wrong
tenant, loss of data, or an outage of the decision API or control plane.

A **personal data breach** (GDPR Art. 4(12)) is a subset: a breach of security leading to the accidental or
unlawful destruction, loss, alteration, unauthorised disclosure of, or access to, personal data.

## Roles

| Role | Who | Responsibility |
| --- | --- | --- |
| Incident lead | [on-call engineer / founder] | Owns the incident until closed: triage, decisions, timeline |
| Communications | [name] | Status page, customer emails, supervisory-authority liaison with the controller |
| Scribe | [name] | Keeps the timeline (UTC) in the incident document |
| Privacy contact | [name, privacy@… — to be set up] | Decides whether it is a personal data breach; drafts controller notifications |

In a team of one, one person holds all roles; the timeline is still kept.

## Severity levels

| Level | Definition | Examples | Response |
| --- | --- | --- | --- |
| SEV1 | Customer data exposed or likely exposed, or a secret that grants access to customer data leaked | Database dump leaked, `FENCEPOST_JWT_SECRET` leaked, cross-tenant data visible | Immediately, around the clock; controller notification clock starts |
| SEV2 | Security control broken without known exposure, or a full outage of the control plane | Auth bypass found, dashboard down, events not ingested for > 1 h | Within [1] hour |
| SEV3 | Degraded service or a low-risk vulnerability | Decision API latency over the 25 ms budget (SDKs fail open), single customer's key leaked | Within [1] business day |

Because SDKs fail open, a decision API outage means customers' sites stay up **unfiltered**; it is at most SEV2
unless data is involved.

## Process

1. **Detect and report.** Anyone who notices something opens an incident: [channel / email]. Sources: alerts
   ([to be configured]), the status page probes, customer reports, `security@` reports (see
   [vulnerability-management.md](vulnerability-management.md)).
2. **Triage.** The incident lead assigns a severity and starts the timeline.
3. **Contain.** Examples with the tools that exist today:
   - leaked SDK key → rotate or revoke it (`api/keys.py`; revocation is immediate);
   - leaked management token → delete it (`api/orgs.py`);
   - leaked `FENCEPOST_JWT_SECRET` → replace it and restart `decide`; every license JWT becomes invalid and SDKs
     refetch with their secret key;
   - leaked `FENCEPOST_SECRET_KEY` → replace it; all sessions and magic links become invalid;
   - customer-side emergency → the customer sets `FENCEPOST_MODE=off`, which takes the SDK out of the path.
4. **Assess personal data.** The privacy contact decides whether personal data is affected, which customers
   (controllers) and which categories of data (see the DPA, Section 4).
5. **Notify.**
   - **Customers (controllers):** without undue delay and within **[48] hours** of becoming aware, so that each
     controller can meet its own **72-hour** deadline to notify its supervisory authority (GDPR Art. 33). Content:
     nature of the breach, categories and approximate number of data subjects and records, likely consequences,
     measures taken or proposed, contact point. Send what is known; follow up as more is learned.
   - **Supervisory authority:** where Fencepost is itself controller (dashboard user accounts), the operator
     notifies the Austrian Datenschutzbehörde within 72 hours unless the breach is unlikely to result in a risk.
   - **Status page:** post an incident for any customer-visible impact (below).
6. **Eradicate and recover.** Fix the cause, restore service, verify.
7. **Post-incident review** within [5] business days for SEV1/SEV2: timeline, root cause, what went well, action
   items with owners. Blameless.
8. **Record.** Every incident, including those judged not to be a breach, is recorded with its reasoning
   (GDPR Art. 33(5)).

## Status page

The public status page (`apps/dashboard/src/routes/(marketing)/status/`) probes `GET /healthz` of the decision
API and the control plane's metrics from the visitor's browser. Incidents are published by adding an entry to
`apps/dashboard/src/lib/status/incidents.ts` (title, impact `minor` | `major` | `outage`, components, timestamps,
updates) and deploying the dashboard. There is no separate status-page provider, so the status page goes down
with the dashboard's hosting. **Plan:** host the status page independently.

## Contacts

| | |
| --- | --- |
| Security reports | [security@… — to be set up] |
| Privacy / DPA | [privacy@… — to be set up] |
| Hosting provider support | [Hetzner / Fly.io support links — to be added] |
| Supervisory authority | Österreichische Datenschutzbehörde, <https://www.dsb.gv.at> |
