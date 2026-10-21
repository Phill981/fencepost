"""Reputation from decide-authored evidence: multi-site agreement, per-site cap,
decay, damping, bounds, keys, TTL."""

from conftest import FakeRedis, make_evidence

from fencepost_scorer.reputation import (
    MAX_SITES_PER_ID,
    SITE_CAP,
    ReputationTracker,
    parse_evidence,
)

HALF_LIFE = 2 * 3600.0
IP_KEY = "fp:rep:ip:203.0.113.0/24"
JA4_KEY = "fp:rep:ja4:t13d1516h2_abcd_efgh"


def make_tracker(t0=1_000_000.0, **kw):
    clock = {"t": t0}
    tracker = ReputationTracker(
        half_life_s=HALF_LIFE, ttl_s=6 * 3600, clock=lambda: clock["t"], **kw
    )
    return tracker, clock


def clean(n, site="site_a", **over):
    return [parse_evidence(make_evidence(site_id=site, **over)) for _ in range(n)]


def abusive(n, site="site_a", **over):
    return [parse_evidence(make_evidence(site_id=site, bad=1, hard=1, **over)) for _ in range(n)]


def from_sites(fn, n_each, sites=("site_a", "site_b", "site_c")):
    out = []
    for s in sites:
        out += fn(n_each, site=s)
    return out


def test_clean_actor_scores_zero():
    tracker, _ = make_tracker()
    tracker.ingest(from_sites(clean, 100))
    assert tracker.snapshot()[IP_KEY] == 0


def test_abusive_actor_seen_by_several_sites_scores_high():
    tracker, _ = make_tracker()
    tracker.ingest(from_sites(abusive, 60))
    snap = tracker.snapshot()
    assert snap[IP_KEY] >= 85
    assert snap[JA4_KEY] >= 85


def test_one_site_alone_can_never_condemn_an_identifier():
    """Regression (audit H1): a single tenant forging bad decisions for a
    victim prefix / common JA4 gets nothing published, however many it sends."""
    tracker, _ = make_tracker()
    tracker.ingest(abusive(100_000, site="site_evil"))
    assert tracker.snapshot()[IP_KEY] == 0
    tracker.ingest(abusive(1000, site="site_evil2"))
    assert tracker.snapshot()[IP_KEY] == 0  # two sites: still below the default 3


def test_per_site_cap_bounds_one_sites_weight():
    """Three colluding sites against an identifier with clean traffic on many
    others: the attackers' volume is capped per site, so the honest majority
    keeps the share low."""
    tracker, _ = make_tracker()
    honest = [f"site_h{i}" for i in range(30)]
    tracker.ingest(from_sites(clean, 200, honest))
    tracker.ingest(from_sites(abusive, 100_000, ("site_e1", "site_e2", "site_e3")))
    rep = tracker.snapshot()[IP_KEY]
    # 3 of 33 sites, each capped at SITE_CAP: share ~ 3/33.
    assert rep <= 10, rep


def test_volume_damping_keeps_small_samples_low():
    tracker, _ = make_tracker()
    tracker.ingest(from_sites(abusive, 1))  # 100% bad, but only 3 decisions
    assert 0 < tracker.snapshot()[IP_KEY] <= 15


def test_decay_lowers_reputation_over_time():
    tracker, clock = make_tracker()
    tracker.ingest(from_sites(abusive, 60))
    before = tracker.snapshot()[IP_KEY]
    clock["t"] += 4 * HALF_LIFE
    after = tracker.snapshot()[IP_KEY]
    assert after < before
    clock["t"] += 20 * HALF_LIFE
    assert tracker.snapshot() == {}


def test_mixed_traffic_scores_between():
    tracker, _ = make_tracker()
    tracker.ingest(from_sites(abusive, 25) + from_sites(clean, 25))
    assert 30 <= tracker.snapshot()[IP_KEY] <= 60


def test_min_sites_is_configurable():
    tracker, _ = make_tracker(min_sites=1)
    tracker.ingest(abusive(int(SITE_CAP)))
    assert tracker.snapshot()[IP_KEY] >= 70


def test_parse_evidence_validates():
    assert parse_evidence(make_evidence(site_id="")) is None
    assert parse_evidence(make_evidence(ip_prefix="", ja4="")) is None
    ev = parse_evidence(make_evidence(ja4="x" * 500, bad=True, hard=1))
    assert ev["ja4"] == "" and ev["bad"] and ev["hard"]
    assert parse_evidence(make_evidence(bad=0, hard=1))["hard"] is False  # hard implies bad
    assert parse_evidence(make_evidence(bad="1"))["bad"] is False


def test_tracker_memory_is_bounded():
    tracker, _ = make_tracker(max_identifiers=100)
    prefixes = [f"10.{i // 256}.{i % 256}.0/24" for i in range(1000)]
    tracker.ingest([parse_evidence(make_evidence(ip_prefix=p, ja4="")) for p in prefixes])
    assert len(tracker) <= 100
    assert tracker.evicted > 0
    tracker2, _ = make_tracker()
    tracker2.ingest([parse_evidence(make_evidence(site_id=f"s{i}")) for i in range(500)])
    assert all(len(e.sites) <= MAX_SITES_PER_ID for e in tracker2._ids.values())


def test_key_format_covers_both_dimensions():
    tracker, _ = make_tracker()
    tracker.ingest(clean(1, ip_prefix="198.51.100.0/24", ja4="t13d_x_y"))
    assert set(tracker.snapshot()) == {"fp:rep:ip:198.51.100.0/24", "fp:rep:ja4:t13d_x_y"}


async def test_publish_writes_integer_values_with_6h_ttl():
    tracker, _ = make_tracker()
    tracker.ingest(from_sites(abusive, 20))
    redis = FakeRedis()
    written = await tracker.publish(redis)
    assert written == 2 == tracker.keys_written
    value, ttl = redis.store[IP_KEY]
    assert ttl == 6 * 3600
    assert 0 < int(value) <= 100


async def test_publish_refreshes_ttl_on_every_flush():
    tracker, clock = make_tracker()
    tracker.ingest(from_sites(abusive, 20))
    redis = FakeRedis()
    await tracker.publish(redis)
    clock["t"] += 60
    tracker.ingest(abusive(10))
    await tracker.publish(redis)
    assert tracker.keys_written == 4
    _, ttl = redis.store[JA4_KEY]
    assert ttl == 6 * 3600
