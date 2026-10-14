"""Config: plain env vars, sane defaults."""

from fencepost_scorer.config import Config


def test_defaults():
    cfg = Config.from_env({})
    assert cfg.kafka_topic == "fencepost.events"
    assert cfg.kafka_group == "fencepost-scorer"
    assert cfg.flush_max_rows == 500
    assert cfg.flush_interval_s == 2.0
    assert cfg.rep_ttl_s == 6 * 3600


def test_env_overrides():
    cfg = Config.from_env(
        {
            "KAFKA_BROKERS": "redpanda:9092",
            "KAFKA_TOPIC": "t",
            "CLICKHOUSE_URL": "http://fp:fencepost@clickhouse:8123",
            "REDIS_URL": "redis://redis:6379/0",
            "FLUSH_MAX_ROWS": "100",
            "REP_HALF_LIFE_S": "3600",
        }
    )
    assert cfg.kafka_brokers == "redpanda:9092"
    assert cfg.kafka_topic == "t"
    assert cfg.clickhouse_url.endswith("@clickhouse:8123")
    assert cfg.flush_max_rows == 100
    assert cfg.rep_half_life_s == 3600.0
