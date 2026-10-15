# Business continuity and availability

## Core property: fail-open

Fencepost is designed so that **an outage of Fencepost never takes a customer's site down**. A failure degrades
filtering, never the customer's availability. This is implemented in every SDK and in the decision API:

| Failure | What happens | Source |
| --- | --- | --- |
| Decision API slow or down | Each decide call has a hard **25 ms** deadline; on timeout or error the request is allowed (`onError: "allow"`, or `"allow-flagged"` to add a header) | SDK READMEs ("decide", "Fail-open guarantees") |
| Internal error or panic inside the SDK | Caught; turned into an allow. Exceptions from the customer's own code are not swallowed | SDK READMEs ("Fail-open guarantees") |
| Internal error inside `decide` | Answers `{"verdict":"allow","reason":"error:..."}` with HTTP 200 | `services/decide/README.md` ("Operational notes") |
| Events endpoint slow or down | Reporting is fire-and-forget with a bounded queue; events are dropped, requests are never delayed (PHP: posted after the response is sent, at most 2 s of worker time) | SDK READMEs ("report", "Fail-open guarantees") |
| License endpoint unreachable | Cached license and bot tables keep working until the JWT expires (24 h); then the SDK becomes a pass-through no-op | SDK READMEs ("refresh-license") |
| Billing problem (402) | SDK becomes a no-op and warns at most hourly; site traffic is never affected | SDK READMEs; `docs/build-plan.txt` ("Non-payment") |
| Customer wants Fencepost out of the path | `FENCEPOST_MODE=off`: no API calls, no events, no headers | SDK READMEs ("Mode precedence and the kill switch") |
| Control plane down | `decide` keeps serving with cached policies (refreshed in the background, the hot path never waits) and cached entitlements | `services/decide/README.md` ("Scoring", license cache 60 s) |
| Bot tables file broken | A broken file never replaces a good snapshot | `services/decide/README.md` ("Hot reload") |

So during an outage the effect is "known bots only" (fast-path from cached tables), then "unfiltered" — and
analytics may have a gap for the outage period.

## Recovery objectives (Plan)

| | Target | Status |
| --- | --- | --- |
| Decision API RTO | [1 h] | Plan — stateless; redeploy the binary |
| Control plane RTO | [4 h] | Plan — depends on Postgres restore |
| Control-plane data RPO | [24 h] | Plan — depends on backups (below) |
| Analytics events RPO | none guaranteed | Events are sampled, best-effort data; loss during an outage is accepted |

## Backups — production TODO

**Not in place.** The repository contains no backup configuration. The build plan intends "managed-ish Postgres
via docker + backups to object storage" on Hetzner (`docs/build-plan.txt`, Foundations).

To do before production:

- [ ] Daily encrypted Postgres backups (control plane: users, orgs, sites, keys, policies, audit log) to object
      storage in a second location, retained [30] days.
- [ ] A restore test at least every [quarter], recorded.
- [ ] Decide whether ClickHouse needs backups at all (30-day raw retention, sampled data) or whether loss is
      acceptable; document the decision.
- [ ] Back up the production secrets (`FENCEPOST_SECRET_KEY`, `FENCEPOST_JWT_SECRET`, `FENCEPOST_INTERNAL_TOKEN`,
      Stripe and email keys) in the password manager.
- [ ] Add backup retention to the DPA (Section 11.2).

## Monitoring — production TODO

What exists: `GET /healthz` on `decide`, a Prometheus-compatible `/metrics` on the control plane
(`config.py`, optionally token-protected), opt-in OpenTelemetry tracing in both services, and the public status
page probing them from the browser.

Not in place: external uptime monitoring, alerting to an on-call person, log aggregation, dashboards for latency
and error rates. See [gap-analysis.md](gap-analysis.md).

## Single points of failure (today)

- One decision API deployment, one events table, one reputation store (see the privacy docs, "Where data lives").
- The status page is served by the dashboard and shares its hosting.
- A team of [one]: the bus factor is a business-continuity risk. **Plan:** a sealed emergency-access procedure
  (credentials in a password manager with a named backup person).
