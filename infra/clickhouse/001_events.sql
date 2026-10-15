-- Fencepost analytics store: sampled request events (build plan §9).
-- Raw retention 30 days. No raw IP is ever stored: the decision API reduces it
-- to ip_prefix (/24 for IPv4, /48 for IPv6) before the row is written. Apply with:
--   docker exec -i fencepost-dev-clickhouse-1 clickhouse-client \
--     --user fencepost --password fencepost -d fencepost < infra/clickhouse/001_events.sql

CREATE TABLE IF NOT EXISTS events (
  ts         DateTime64(3),
  site_id    String,
  request_id String,
  route      String,
  method     LowCardinality(String),
  status     UInt16,
  family     LowCardinality(String),
  verified   UInt8,
  score      UInt8,
  verdict    LowCardinality(String),
  mode       LowCardinality(String),
  ip_prefix  String,
  asn        UInt32,
  country    LowCardinality(String),
  ja4        String,
  ua_hash    UInt64,
  latency_us UInt32,
  fastpath   UInt8
) ENGINE = MergeTree
  PARTITION BY toDate(ts)
  ORDER BY (site_id, ts)
  TTL toDateTime(ts) + INTERVAL 30 DAY;

-- Hourly rollups kept 13 months for long-range dashboard views.
-- 003_hourly_weighted.sql replaces this SELECT with sum(sample_rate) (real
-- requests); the count() below is only the definition a fresh install starts from.
CREATE MATERIALIZED VIEW IF NOT EXISTS events_hourly
ENGINE = SummingMergeTree
PARTITION BY toYYYYMM(hour)
ORDER BY (site_id, hour, family, verdict)
TTL hour + INTERVAL 13 MONTH
AS SELECT
  toStartOfHour(ts) AS hour,
  site_id,
  family,
  verdict,
  count() AS requests,
  sum(fastpath) AS fastpath
FROM events
GROUP BY hour, site_id, family, verdict;
