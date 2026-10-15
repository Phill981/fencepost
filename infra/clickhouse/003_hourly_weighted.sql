-- v0.2 hourly rollup: count REAL requests, not sampled event rows.
-- Idempotent: safe to re-run on every boot (the sim lab does) and on a
-- populated database. Needs 002_referer.sql (the sample_rate column) first.
-- Apply after 002:
--   docker exec -i fencepost-dev-clickhouse-1 clickhouse-client \
--     --user fencepost --password fencepost -d fencepost --multiquery < infra/clickhouse/003_hourly_weighted.sql
--
-- 001 defined events_hourly with requests = count(). Since 002 a sampled
-- plain allow (kept 1-in-10) stands for sample_rate = 10 requests, so the
-- rollup under-counted allowed (mostly human) traffic ~10x. This swaps the
-- view's SELECT in place with MODIFY QUERY: no DROP, no data copied, the
-- target table, its columns, ORDER BY and 13-month TTL are unchanged, and
-- re-running it with the same SELECT is a no-op. fastpath is weighted the
-- same way so fastpath / requests stays a ratio of real decisions.
--
-- LIMITS — existing rollup rows cannot be re-weighted:
--   * rows rolled up before this migration counted every event once. The
--     rollup keeps no per-row sample_rate, so they cannot be corrected in
--     place: hours before the cut-over keep under-counting sampled allows.
--   * events older than raw retention (30 days) are gone, so those hours can
--     never be rebuilt. Hours still inside raw retention COULD be rebuilt
--     from `events` (delete the hours from the view, re-insert
--     SELECT ... sum(sample_rate) ... for them) — deliberately NOT done here,
--     because a backfill is not idempotent on a SummingMergeTree and this
--     file runs on every boot. Treat the cut-over hour as a series break.
--   * the hour in which this runs is mixed (part count(), part weighted).
-- Nothing in the control plane reads events_hourly today (all dashboard
-- numbers come from `events` with sum(sample_rate)), so no number shown to a
-- user changes because of these limits.
--
-- Tested on ClickHouse 24.8 (the dev + lab image), where MODIFY QUERY on a
-- materialized view needs no extra setting.

ALTER TABLE events_hourly MODIFY QUERY
SELECT
  toStartOfHour(ts) AS hour,
  site_id,
  family,
  verdict,
  sum(sample_rate) AS requests,
  sum(fastpath * sample_rate) AS fastpath
FROM events
GROUP BY hour, site_id, family, verdict;
