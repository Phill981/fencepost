-- v0.3 pay-per-crawl (beta): mark request events that were charged.
-- Idempotent: safe to re-run on every boot (the sim lab does). Apply after 004:
--   docker exec -i fencepost-dev-clickhouse-1 clickhouse-client \
--     --user fencepost --password fencepost -d fencepost --multiquery < infra/clickhouse/005_charged.sql
--
-- charged: 1 when the SDK let a verified crawler through on a charged allow
--   (decide answered charged:true, the response carried crawler-charged).
--   The SDKs send it as a boolean `charged` in their event rows and never
--   sample a charged allow away, so the row's sample_rate is 1. decide's
--   /v1/events normalisation maps true → 1; producers that do not send the
--   field (older SDKs, the simulator) get the DEFAULT 0. This is a convenience
--   for joining traffic and charges in one query — crawl_ledger
--   (004_crawl_ledger.sql), written by decide itself, stays the source of truth
--   for what would be billed.

ALTER TABLE events ADD COLUMN IF NOT EXISTS charged UInt8 DEFAULT 0;
