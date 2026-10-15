-- ML scoring pipeline (docs/adr/0003-ml-scoring.md): one row per SAMPLED
-- decision with its feature vector, the rule score/verdict that was served,
-- and the shadow model's score when one is loaded.
-- Idempotent: safe to re-run on every boot (the sim lab does). Apply after 005:
--   docker exec -i fencepost-sim-clickhouse-1 clickhouse-client \
--     --user fencepost --password fencepost -d fencepost --multiquery < infra/clickhouse/006_features.sql
--
-- Written by the decision API itself (services/decide, internal/model) only
-- when FEATURE_LOGGING=1 (default off), sampled at FEATURE_LOG_RATE (default
-- 0.01). sample_rate is the row WEIGHT, 1 / probability (0.01 → 100), the
-- same sum(sample_rate) convention as events and crawl_ledger.
--
-- features: Float32 array laid out by feature_version (v1 = 31 features,
--   names in services/decide/internal/model/features.go and
--   services/trainer/src/fencepost_trainer/features.py). Never contains a
--   raw IP, UA, path or JA4 string — only flags, bands, counts and scores.
-- rule_score / rule_band / verdict / mode: what decide actually served.
-- evidence: the rule layers' evidence strings (same vocabulary as the
--   decision's signal trail), kept for weak labelling and debugging.
-- shadow_score: the shadow model's 0-100 score, NULL when no model is
--   loaded. Shadow only: it never influenced the verdict in this row.
-- model_id: meta.model_id of the loaded model file ('' when none).
--
-- Rows from the sim lab are SYNTHETIC traffic; never train a model meant
-- for production on them.

CREATE TABLE IF NOT EXISTS features (
  ts               DateTime64(3),
  site_id          String,
  request_id       String,
  feature_version  UInt16,
  features         Array(Float32),
  rule_score       UInt8,
  rule_band        LowCardinality(String),
  verdict          LowCardinality(String),
  mode             LowCardinality(String),
  family           LowCardinality(String),
  family_group     LowCardinality(String),
  evidence         Array(LowCardinality(String)),
  shadow_score     Nullable(UInt8),
  model_id         LowCardinality(String),
  sample_rate      Float32 DEFAULT 1
) ENGINE = MergeTree
  PARTITION BY toDate(ts)
  ORDER BY (site_id, ts)
  TTL toDateTime(ts) + INTERVAL 180 DAY;
