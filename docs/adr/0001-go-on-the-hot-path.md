# ADR 0001 · Go on the hot path, FastAPI for the control plane

**Status:** accepted · 2026-10-14

## Context

The decision API sits in the customer's request path; every millisecond of added
latency is theirs, not ours. The control plane is CRUD, billing webhooks, policy
compilation and scheduled jobs at hundreds of requests per hour.

## Decision

- `services/decide` is Go 1.23 (chi, in-memory tables, Redis counters): sub-millisecond
  answers, a single static binary per PoP, predictable memory.
- `apps/control` is FastAPI + SQLAlchemy 2 + Pydantic v2: typed schemas generate the
  OpenAPI spec the dashboard and SDKs consume, and Python stays the natural home for
  the eventual ML scorer.
- Rust was considered for the hot path and rejected for v1: hiring and iteration speed
  outweigh the unneeded extra headroom at this scale.

## Consequences

Two languages in the monorepo, but the hot path never takes a DB hit and the
latency budget (p50 < 3 ms, p99 < 15 ms incl. network) is achievable on small PoPs.
