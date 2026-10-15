# Fencepost scorer

Consumer side of the event pipeline. The decision API (`services/decide`,
`EVENTS_SINK=kafka`) produces request-event rows to the Redpanda topic
`fencepost.events`; the scorer consumes them and owns the analytics insert:

```
decide ──produce──▶ Redpanda topic fencepost.events
                        │
                     scorer (this service, consumer group fencepost-scorer)
                        ├──batched JSONEachRow INSERT──▶ ClickHouse events
                        └──rolling aggregates──▶ Redis fp:rep:{ip|asn|ja4}:<id>
                                                   ▲ read back by decide for
                                                     shared-reputation scoring
```

Messages are JSON objects shaped exactly like the ClickHouse `events` schema
(`infra/clickhouse/001_events.sql` + `002_referer.sql`). The v0.2 fields
`referer_host` (cross-site Referer host only) and `sample_rate` (requests the
row stands for) are optional: absent → the column DEFAULTs ('' / 1), mistyped
→ repaired, so older producers keep working. The scorer batches rows (flush every 2 s
or 500 rows), inserts them with the same `JSONEachRow` + async-insert settings
decide used when it wrote directly, and maintains per-`ip_prefix` / `asn` /
`ja4` reputation keys (`fp:rep:*`, integer 0-100, higher = worse, 6 h TTL,
exponential decay with a ~2 h half-life — formula documented in
`src/fencepost_scorer/reputation.py`). Malformed messages are skipped and
counted; failed inserts are retried with backoff and spilled to a bounded
in-memory buffer (oldest dropped with a counter) so a batch is never lost
silently. One metering line is logged every 30 s:
`consumed= inserted= malformed= rep_keys_written= spill= dropped=`.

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
`_reputation_keys_total`, `_spilled_total` and `_dropped_total`. It is a
plain asyncio responder rather than a web framework — two routes do not
justify the dependency — and it runs as its own task, so a failed scrape can
never interrupt consumption.
