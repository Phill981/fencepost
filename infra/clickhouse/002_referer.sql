-- v0.2 event columns: AI referral tracking + honest sampling weights.
-- Idempotent: safe to re-run on every boot and on an already-populated table.
-- Apply after 001_events.sql:
--   docker exec -i fencepost-dev-clickhouse-1 clickhouse-client \
--     --user fencepost --password fencepost -d fencepost --multiquery < infra/clickhouse/002_referer.sql
--
-- referer_host: the Referer HOST only (lowercased, no scheme/port/path/query,
--   leading "www." stripped), and only for cross-site referers. The SDKs never
--   send the Referer URL to the events pipeline; decide re-sanitises it. '' =
--   no / same-site referer. Low cardinality by construction.
-- sample_rate: how many requests this row stands for. The SDKs keep 1-in-10
--   plain allows (sample_rate = 10) and every non-allow / flagged allow
--   (sample_rate = 1). Aggregates that want real request counts use
--   sum(sample_rate) instead of count(). Rows written before this migration
--   read back as 1 (the column DEFAULT), i.e. their sampled allows stay
--   under-counted 10x — the same as before.

ALTER TABLE events ADD COLUMN IF NOT EXISTS referer_host LowCardinality(String) DEFAULT '';
ALTER TABLE events ADD COLUMN IF NOT EXISTS sample_rate UInt16 DEFAULT 1;
