# Fencepost scorer

Consumer side of the event pipeline. The decision API (`services/decide`,
`EVENTS_SINK=kafka`) produces request-event rows to the Redpanda topic
`fencepost.events`; the scorer consumes them and owns the analytics insert:

```
decide ──produce──▶ Redpanda topic fencepost.events
                        │
                     scorer (this service, consumer group fencepost-scorer)
                        ├──batched JSONEachRow INSERT──▶ ClickHouse events
                        └──rolling aggregates──▶ Redis fp:rep:{ip|ja4}:<id>
                                                   ▲ read back by decide for
                                                     shared-reputation scoring
```

Messages are JSON objects shaped exactly like the ClickHouse `events` schema
(`infra/clickhouse/001_events.sql` + `002_referer.sql`). The v0.2 fields
`referer_host` (cross-site Referer host only) and `sample_rate` (requests the
row stands for) are optional: absent → the column DEFAULTs ('' / 1), mistyped
→ repaired, so older producers keep working. The scorer batches rows (flush every 2 s
or 500 rows), inserts them with the same `JSONEachRow` + async-insert settings
decide used when it wrote directly, and maintains per-`ip_prefix` / `ja4`
reputation keys (`fp:rep:*`, integer 0-100, higher = worse, 6 h TTL,
exponential decay with a ~2 h half-life — formula documented in
`src/fencepost_scorer/reputation.py`) from decide's evidence messages only. Malformed messages are skipped and
counted; failed inserts are retried with backoff and spilled to a bounded
in-memory buffer (oldest dropped with a counter) so a batch is never lost
silently. One metering line is logged every 30 s:
`consumed= inserted= malformed= evidence= rep_keys_written= spill= dropped=`.

## Reputation

Shared reputation is cross-tenant (one site's traffic raises the score of an
IP prefix / JA4 on every other site of the region), so only
**decide-authored evidence** feeds it:

- **Two kinds of message on one topic.** Event rows (no header) are tenant
  input forwarded by decide from `POST /v1/events`: inserted into ClickHouse,
  **never** counted towards reputation — their score, verdict and
  `sample_rate` are whatever the tenant claims. Evidence messages carry the
  Kafka header `fp-kind: evidence`, which only decide's producer sets (one per
  `/v1/decide` decision on unverified traffic: `site_id`, `ip_prefix`, `ja4`,
  `bad` = score before reputation ≥ 60, `hard` = bad and block/limit). They
  are folded into reputation and never inserted. A row whose *body* looks
  like evidence but has no header is a row.
- **Multi-site agreement, per-site cap.** A tenant still chooses which IP /
  JA4 its decide calls are about. Each site's contribution per identifier is
  kept separately and capped at 50 decayed decisions, and the published value
  is 0 until `REP_MIN_SITES` (default 3) distinct sites reported bad evidence.
  One tenant — however much it sends — cannot condemn a victim prefix or a
  common browser JA4. Sybil tenants are the residual risk
  (docs/security/threat-model.md).
- **Bounded memory.** At most `REP_MAX_IDS` identifiers (lowest volume
  evicted first) and 64 sites per identifier.
- **Pipelined writes.** All live `fp:rep:*` keys are written with `SET … EX`
  (6 h TTL) in one non-transactional Redis pipeline — one round trip per
  flush, not one per key. A client without `pipeline()` falls back to
  per-key `SET`s.
- **Survives Redis outages.** A failed publish never stops the consumer and
  never loses the events (the ClickHouse insert already ran). The aggregates
  stay in memory and every flush writes the full snapshot, so the next
  successful publish catches up. Each failure logs a warning and increments
  `fencepost_scorer_reputation_publish_failures_total`.

`fp:rep:asn:*` is no longer written: evidence has no ASN (decide has no ASN
database), and decide never read it.

## Data regions

One scorer runs **per data region**. Decide publishes each site's events to
its region's topic (`KAFKA_TOPIC_<REGION>`, e.g. `fencepost.events.us`), and
that region's scorer inserts them into that region's ClickHouse and writes
`fp:rep:*` into that region's Redis, which decide reads only for sites of the
same region (`REPUTATION_REDIS_URL_<REGION>`). Reputation is therefore
regional: the keys are IP prefixes / JA4s (personal data or close to it), so
an EU visitor's prefix is never stored in, or looked up against, the US
store, and vice versa. The cost is that an abusive prefix seen on US sites
does not raise its score on EU sites; a deployment could share only coarse,
non-personal aggregates across regions, but this one does not.

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `KAFKA_BROKERS` | `localhost:19092` | bootstrap servers (comma-separated) |
| `KAFKA_TOPIC` | `fencepost.events` | topic to consume |
| `KAFKA_GROUP` | `fencepost-scorer` | consumer group id |
| `CLICKHOUSE_URL` | `http://localhost:8123` | HTTP endpoint; userinfo (`http://user:pass@host`) becomes basic auth, repo convention |
| `REDIS_URL` | `redis://localhost:6379/0` | where `fp:rep:*` keys are written |
| `FLUSH_INTERVAL_S` | `2` | max seconds between flushes |
| `FLUSH_MAX_ROWS` | `500` | flush when this many rows are buffered |
| `LOG_EVERY_S` | `30` | metering log cadence |
| `METRICS_PORT` | `9100` | health (`/healthz`) and Prometheus (`/metrics`) endpoint port; `0` disables it |
| `REP_TTL_S` | `21600` | TTL on reputation keys (6 h) |
| `REP_HALF_LIFE_S` | `7200` | reputation decay half-life (2 h) |
| `REGION` | `eu` | data region this instance serves; for a non-default region the topic/group default to `fencepost.events.<region>` / `fencepost-scorer-<region>` |
| `REP_MIN_SITES` | `3` | distinct sites that must report bad evidence before an identifier gets a non-zero reputation (the sim lab, with one site, sets 1) |
| `REP_MAX_IDS` | `200000` | identifiers tracked in memory |

## Run

```sh
cd services/scorer
uv sync
uv run python -m fencepost_scorer.main      # against local brokers/CH/Redis

uv run ruff check .                         # lint
uv run pytest                               # tests (no real Kafka/CH/Redis)
```

In the sim lab it is built and wired by `sim/docker-compose.yml`
(`docker compose up --build scorer`); see the "Event pipeline" section of
`sim/README.md` for how to inspect the flow.

## Health and metrics

`GET /healthz` and `GET /metrics` on `METRICS_PORT` (9100 by default). The
metrics are the consumer's own counters in Prometheus exposition format:
`fencepost_scorer_consumed_total`, `_inserted_total`, `_malformed_total`,
`_reputation_keys_total`, `_reputation_publish_failures_total`,
`_spilled_total` and `_dropped_total`. It is a
plain asyncio responder rather than a web framework — two routes do not
justify the dependency — and it runs as its own task, so a failed scrape can
never interrupt consumption.
