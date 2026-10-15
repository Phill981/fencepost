-- v0.3 pay-per-crawl (beta) ledger: one row per pay-per-crawl decision.
-- Idempotent: safe to re-run on every boot (the sim lab does). Apply after 003:
--   docker exec -i fencepost-dev-clickhouse-1 clickhouse-client \
--     --user fencepost --password fencepost -d fencepost --multiquery < infra/clickhouse/004_crawl_ledger.sql
--
-- Written by the decision API itself (services/decide, internal/api/charge.go),
-- not by the SDKs: only decide sees the price evaluation, and the shipped SDKs
-- report a 402 as an ordinary "block" event. Every charge decision is written
-- (no sampling), so sample_rate is 1; the column exists so the control plane
-- aggregates with the same sum(sample_rate) weighting it uses everywhere.
--
-- outcome:
--   charged          enforce: verified crawler declared crawler-max-price >= price
--                    (or crawler-exact-price == price) and was let through. This is
--                    what WOULD be billed — no money is settled in the beta.
--   payment_required enforce: verified crawler got HTTP 402 + crawler-price.
--   would_charge     monitor: a verified crawler hit a charge rule (nothing changed).
--   unverified       the identity could not be verified, so the fallback applied.
-- price_micros / offer_micros: USD * 1e6 (integers: no float rounding in sums).
-- No IP and no UA are stored; the family id is the billing identity.

CREATE TABLE IF NOT EXISTS crawl_ledger (
  ts            DateTime64(3),
  site_id       String,
  request_id    String,
  route         String,
  family        LowCardinality(String),
  family_group  LowCardinality(String),
  verified      UInt8,
  mode          LowCardinality(String),
  outcome       LowCardinality(String),
  price_micros  UInt64,
  offer_micros  UInt64,
  rule          String,
  sample_rate   UInt16 DEFAULT 1
) ENGINE = MergeTree
  PARTITION BY toDate(ts)
  ORDER BY (site_id, ts)
  TTL toDateTime(ts) + INTERVAL 400 DAY;
