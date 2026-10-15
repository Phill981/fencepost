import pytest

from fencepost_trainer.features import FEATURE_NAMES
from fencepost_trainer.labels import Label, label, label_vector
from fencepost_trainer.synthetic import PROFILES, finalize


def human(**kw):
    f = {n: 0.0 for n in FEATURE_NAMES}
    f.update(id_none=1, layer2_ran=1, late_ran=1, ja4_present=1, hdr_count=5)
    f.update(kw)
    return f


def test_positives_in_precedence_order():
    assert label(human(id_spoofed=1, id_none=0, challenge_passed=1)) == Label(1, "impersonator")
    assert label(human(bh_honeypot=1, ua_raw_tool=1)) == Label(1, "honeypot")
    assert label(human(bh_honeypot_offender=1)) == Label(1, "honeypot")
    assert label(human(ua_raw_tool=1)) == Label(1, "raw_tool")
    assert label(human(verified=1, id_none=0, id_family_verified=1)) == Label(1, "verified_crawler")
    assert label(human(id_search_verified=1, id_none=0)) == Label(1, "verified_crawler")
    assert label(human(wba_status=1)) == Label(1, "verified_crawler")


def test_positive_beats_challenge():
    # A raw tool that somehow passed the challenge is still a raw tool.
    assert label(human(ua_raw_tool=1, challenge_passed=1)).y == 1


def test_challenge_human_needs_clean_late_layers():
    assert label(human(challenge_passed=1)) == Label(0, "challenge_human")
    assert label(human(challenge_passed=1, bh_metronomic=1), weak_negatives=False).y is None
    assert label(human(challenge_passed=1, late_ran=0, bh_no_assets=-1)).y is None


def test_browser_like_is_weak_and_optional():
    assert label(human()) == Label(0, "browser_like")
    assert label(human(), weak_negatives=False) == Label(None, "unlabelled")
    for kw in (
        {"ip_datacenter": 1},
        {"hdr_no_accept_language": 1},
        {"rate_bucket": 1},
        {"bh_no_assets": 1},
        {"rep_ip_band": 1},
        {"ja4_ua_rotation": 1},
        {"id_none": 0, "id_family_unverified": 1},
    ):
        assert label(human(**kw)).y is None, kw


def test_unverified_family_and_rotator_stay_unlabelled():
    f = human(id_none=0, id_family_unverified=1, late_ran=0)
    assert label(f).y is None
    rot = human(ja4_ua_rotation=1, bh_no_assets=1, hdr_no_accept_language=1, rep_ip_band=2)
    assert label(rot) == Label(None, "unlabelled")


def test_label_vector_matches_dict():
    f = human(ua_raw_tool=1)
    assert label_vector([f[n] for n in FEATURE_NAMES]) == label(f)


@pytest.mark.parametrize("p", PROFILES, ids=lambda p: p.name)
def test_synthetic_profiles_label_as_documented(p):
    import numpy as np

    rng = np.random.default_rng(1)
    got = {label(finalize(p.make(rng))).source for _ in range(200)}
    expected = {
        "gptbot_impersonator": {"impersonator"},
        "raw_tools": {"raw_tool"},
        "googlebot_verified": {"verified_crawler"},
        "gptbot_verified": {"verified_crawler"},
        "bytespider": {"unlabelled"},
        "honeypot_scraper": {"honeypot"},
        "ua_rotator": {"unlabelled"},
    }
    if p.name in expected:
        assert got <= expected[p.name], got
    if p.name == "human_challenge":
        assert "challenge_human" in got


def test_negatives_ignore_is_explicit_and_limited():
    f = human(bh_no_assets=1)
    assert label(f).y is None
    assert label(f, ignore=frozenset({"bh_no_assets"})) == Label(0, "browser_like")
    # never waives a positive, and only soft flags may be waived
    assert label(human(bh_honeypot=1), ignore=frozenset({"bh_no_assets"})).y == 1
    with pytest.raises(ValueError):
        label(f, ignore=frozenset({"bh_honeypot"}))
