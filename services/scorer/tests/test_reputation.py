"""Reputation formula: clean low, abusive high, decay, damping, keys, TTL."""

from conftest import FakeRedis, make_row

from fencepost_scorer.reputation import ReputationTracker

HALF_LIFE = 2 * 3600.0


def make_tracker(t0=1_000_000.0):
    clock = {"t": t0}
    tracker = ReputationTracker(half_life_s=HALF_LIFE, ttl_s=6 * 3600, clock=lambda: clock["t"])
    return tracker, clock


def clean(n):
    return [make_row(request_id=f"c{i}", score=5, verdict="allow") for i in range(n)]


def abusive(n):
    return [make_row(request_id=f"a{i}", score=95, verdict="block") for i in range(n)]


def test_clean_actor_scores_zero():
    tracker, _ = make_tracker()
    tracker.ingest(clean(200))
    snap = tracker.snapshot()
    assert snap["fp:rep:ip:203.0.113.0/24"] == 0
    assert snap["fp:rep:asn:64500"] == 0


def test_abusive_actor_scores_high():
    tracker, _ = make_tracker()
    tracker.ingest(abusive(200))
    snap = tracker.snapshot()
    assert snap["fp:rep:ip:203.0.113.0/24"] >= 85
    assert snap["fp:rep:ja4:t13d1516h2_abcd_efgh"] >= 85


def test_volume_damping_keeps_small_samples_low():
    tracker, _ = make_tracker()
    tracker.ingest(abusive(3))  # 100% bad, but only 3 events
    snap = tracker.snapshot()
    assert 0 < snap["fp:rep:ip:203.0.113.0/24"] <= 15


def test_decay_lowers_reputation_over_time():
    tracker, clock = make_tracker()
    tracker.ingest(abusive(200))
    before = tracker.snapshot()["fp:rep:ip:203.0.113.0/24"]
    clock["t"] += 4 * HALF_LIFE  # 8 h of silence -> volume / 16
    after = tracker.snapshot()["fp:rep:ip:203.0.113.0/24"]
    assert after < before
    clock["t"] += 20 * HALF_LIFE  # long silence -> pruned entirely
    assert tracker.snapshot() == {}


def test_mixed_traffic_scores_between():
    tracker, _ = make_tracker()
    tracker.ingest(abusive(100) + clean(100))
    rep = tracker.snapshot()["fp:rep:ip:203.0.113.0/24"]
    assert 30 <= rep <= 60


def test_blank_identifiers_are_skipped():
    tracker, _ = make_tracker()
    tracker.ingest([make_row(ip_prefix="", asn=0, ja4="")])
    assert tracker.snapshot() == {}


def test_key_format_covers_all_three_dimensions():
    tracker, _ = make_tracker()
    tracker.ingest([make_row(ip_prefix="198.51.100.0/24", asn=15169, ja4="t13d_x_y")])
    assert set(tracker.snapshot()) == {
        "fp:rep:ip:198.51.100.0/24",
        "fp:rep:asn:15169",
        "fp:rep:ja4:t13d_x_y",
    }


async def test_publish_writes_integer_values_with_6h_ttl():
    tracker, _ = make_tracker()
    tracker.ingest(abusive(50))
    redis = FakeRedis()
    written = await tracker.publish(redis)
    assert written == 3 == tracker.keys_written
    value, ttl = redis.store["fp:rep:ip:203.0.113.0/24"]
    assert ttl == 6 * 3600
    assert 0 <= int(value) <= 100


async def test_publish_refreshes_ttl_on_every_flush():
    tracker, clock = make_tracker()
    tracker.ingest(abusive(50))
    redis = FakeRedis()
    await tracker.publish(redis)
    clock["t"] += 60
    tracker.ingest(abusive(10))
    await tracker.publish(redis)
    assert tracker.keys_written == 6  # 3 keys, written twice
    _, ttl = redis.store["fp:rep:asn:64500"]
    assert ttl == 6 * 3600


def sampled_allows(n):
    """n kept 1-in-10 plain allows: each row stands for 10 real requests."""
    return [
        make_row(request_id=f"s{i}", score=5, verdict="allow", sample_rate=10) for i in range(n)
    ]


def test_sampled_allows_weigh_by_sample_rate():
    # 100 real human requests arrive as 10 sampled rows, next to 10 blocks.
    # Real mix: 10 / 110 requests bad + hard. Row counting would read 10 / 20.
    weighted, _ = make_tracker()
    weighted.ingest(abusive(10) + sampled_allows(10))
    rep = weighted.snapshot()["fp:rep:ip:203.0.113.0/24"]
    # n = 110, weight = 110/130, share = 10/110 -> round(100 * 0.846 * 0.0909) = 8
    assert rep == 8

    # The same real traffic sent unsampled (100 clean rows) scores the same.
    unsampled, _ = make_tracker()
    unsampled.ingest(abusive(10) + clean(100))
    assert unsampled.snapshot()["fp:rep:ip:203.0.113.0/24"] == rep

    # Row counting (sample_rate ignored) would have more than tripled it.
    rowcount, _ = make_tracker()
    rowcount.ingest(abusive(10) + clean(10))
    assert rowcount.snapshot()["fp:rep:ip:203.0.113.0/24"] == 25


def test_missing_or_bogus_sample_rate_weighs_one():
    from fencepost_scorer.reputation import row_weight

    assert row_weight(make_row()) == 1.0
    assert row_weight(make_row(sample_rate=10)) == 10.0
    assert row_weight(make_row(sample_rate=0)) == 1.0
    assert row_weight(make_row(sample_rate="10")) == 1.0
    assert row_weight(make_row(sample_rate=True)) == 1.0
    assert row_weight(make_row(sample_rate=10**6)) == 1000.0
