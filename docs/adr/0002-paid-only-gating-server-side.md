# ADR 0002 · Paid-only gating is enforced server-side

**Status:** accepted · 2026-10-14

## Context

The SDKs are open source and must be, for trust and install friction. Payment
enforcement in client code never holds.

## Decision

The SDK is an empty shell without a live key. All intelligence is server-side and
metered:

- **Keys:** per-site secret (`fp_live_…`/`fp_test_…`), hashed at rest, rotatable with a
  24 h overlap window.
- **License token:** on boot and every 6 h the SDK exchanges its key for a 24 h JWT
  (plan, site, quotas, table version). Fast-path tables are served only to valid
  token holders.
- **Entitlement:** the decision API validates the JWT signature on every call (no DB
  hit) plus a 60 s per-site entitlement cache fed by Stripe webhooks.
- **Non-payment:** 7-day grace → key suspended → `/v1/license` returns 402 → the SDK
  becomes a fail-open no-op. Customer traffic is never affected.

## Consequences

A Fencepost outage degrades to "known bots only" (cached tables) for up to 24 h, then
to a no-op — never to a customer outage. Fail-open is non-negotiable in every SDK.
