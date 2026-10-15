"""Synthetic feature rows generated from the sim lab's traffic profiles
(sim/simulator/main.py), so the whole pipeline — label, train, export, Go
evaluator, eval report — can run without ClickHouse or Docker.

THIS IS NOT TRAINING DATA. The distributions below are hand-written guesses
of what decide produces for each simulator profile; a model trained on them
learns those guesses back. Use it to test the pipeline, nothing else.

Two profiles exist only here (marked synthetic_only) because the simulator
never produces them but the labelling function needs them: humans who pass
the client challenge and scrapers that walk into a honeypot.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from .features import FEATURE_NAMES

# Weights from services/decide/internal/score/score.go (seed values).
W = {
    "verified": 90,
    "unverified": 75,
    "spoofed": 96,
    "search": 10,
    "raw_tool": 50,
    "datacenter": 25,
    "no_accept_language": 10,
    "no_accept": 8,
    "no_referer": 5,
    "rate_high": 20,
    "rate_medium": 10,
    "honeypot": 40,
    "honeypot_repeat": 20,
    "no_assets": 15,
    "metronomic": 15,
    "ja4_rotation": 25,
    "ja4_raw_tool": 20,
    "rep_high": 20,
    "rep_medium": 10,
    "challenge_passed": -30,
}


def _clamp(v: float) -> int:
    return int(max(0, min(100, v)))


def _rate_bonus(f: dict) -> int:
    return {2: W["rate_high"], 1: W["rate_medium"]}.get(int(f["rate_bucket"]), 0)


def rule_score_l13(f: dict) -> int:
    """Layers 1-3 of score.Evaluate, from a v1 feature dict."""
    if f["wba_status"] == 1:
        return W["verified"]
    if f["id_search_verified"]:
        return W["search"]
    if f["id_search_unverified"]:
        return W["unverified"]
    if f["id_spoofed"]:
        return _clamp(W["spoofed"] + _rate_bonus(f))
    if f["id_family_verified"]:
        return W["verified"]
    if f["id_family_unverified"]:
        return _clamp(W["unverified"] + _rate_bonus(f))
    s = (
        W["raw_tool"] * (f["ua_raw_tool"] == 1)
        + W["datacenter"] * (f["ip_datacenter"] == 1)
        + W["no_accept_language"] * f["hdr_no_accept_language"]
        + W["no_accept"] * f["hdr_no_accept"]
        + W["no_referer"] * f["hdr_no_referer"]
        + _rate_bonus(f)
    )
    return _clamp(s)


def late_points(f: dict) -> int:
    rep = {2: W["rep_high"], 1: W["rep_medium"]}
    return (
        W["honeypot"] * (f["bh_honeypot"] == 1)
        + W["honeypot_repeat"] * (f["bh_honeypot_offender"] == 1)
        + W["no_assets"] * (f["bh_no_assets"] == 1)
        + W["metronomic"] * (f["bh_metronomic"] == 1)
        + W["ja4_rotation"] * (f["ja4_ua_rotation"] == 1)
        + W["ja4_raw_tool"] * (f["ja4_raw_tool_shape"] == 1)
        + rep.get(int(f["rep_ip_band"]), 0)
        + rep.get(int(f["rep_ja4_band"]), 0)
    )


@dataclass(frozen=True)
class Profile:
    name: str
    share: float
    make: Callable[[np.random.Generator], dict]
    synthetic_only: bool = False


def _base() -> dict:
    return {n: 0.0 for n in FEATURE_NAMES}


def _rate(f: dict, rpm: int) -> None:
    f["rate_pm"] = float(min(rpm, 10000))
    f["rate_bucket"] = 2.0 if rpm >= 120 else 1.0 if rpm >= 30 else 0.0


def _browser(rng: np.random.Generator, f: dict) -> None:
    f["id_none"] = 1
    f["hdr_no_referer"] = float(rng.random() < 0.3)
    f["hdr_count"] = 4.0 + (1 - f["hdr_no_referer"])
    f["ja4_present"] = 1
    _rate(f, int(rng.poisson(4)))


def _crawler(kind: str, *, verified: bool) -> Callable[[np.random.Generator], dict]:
    def make(rng: np.random.Generator) -> dict:
        f = _base()
        f[kind] = 1
        f["verified"] = float(verified)
        f["hdr_no_accept_language"] = 1
        f["hdr_no_referer"] = 1
        f["hdr_count"] = 3
        f["ja4_present"] = 1
        _rate(f, int(rng.poisson(6)))
        return f

    return make


def human_browser(rng: np.random.Generator) -> dict:
    f = _base()
    _browser(rng, f)
    # The simulator's humans fetch no js/css/img, so asset starvation fires
    # for many of them in the lab; mirrored here on purpose.
    f["bh_no_assets"] = float(rng.random() < 0.4)
    f["bh_metronomic"] = float(rng.random() < 0.02)
    f["rep_ip_band"] = float(rng.random() < 0.03)
    return f


def human_challenge(rng: np.random.Generator) -> dict:
    f = human_browser(rng)
    f["challenge_enabled"] = f["challenge_token_present"] = f["challenge_passed"] = 1
    f["bh_no_assets"] = float(rng.random() < 0.1)
    return f


def impersonator(rng: np.random.Generator) -> dict:
    f = _crawler("id_spoofed", verified=False)(rng)
    _rate(f, int(rng.poisson(2)))
    return f


def raw_tool(rng: np.random.Generator) -> dict:
    f = _base()
    f.update(
        id_none=1,
        ua_raw_tool=1,
        ip_datacenter=1,
        hdr_no_accept_language=1,
        hdr_no_referer=1,
        hdr_count=2,
        ja4_present=1,
    )
    _rate(f, int(rng.poisson(3)))
    return f


def ua_rotator(rng: np.random.Generator) -> dict:
    f = _base()
    f.update(id_none=1, hdr_no_accept_language=1, hdr_no_referer=1, hdr_count=2, ja4_present=1)
    _rate(f, int(rng.normal(30, 6)))
    f["ja4_ua_rotation"] = float(rng.random() < 0.9)
    f["bh_no_assets"] = float(rng.random() < 0.9)
    f["bh_metronomic"] = float(rng.random() < 0.3)
    f["rep_ip_band"] = float(rng.choice([0, 1, 2], p=[0.2, 0.3, 0.5]))
    f["rep_ja4_band"] = float(rng.choice([0, 1, 2], p=[0.4, 0.3, 0.3]))
    return f


def honeypot_scraper(rng: np.random.Generator) -> dict:
    f = _base()
    _browser(rng, f)
    f["hdr_no_accept_language"] = float(rng.random() < 0.5)
    f["bh_honeypot"] = float(rng.random() < 0.6)
    f["bh_honeypot_offender"] = 1.0 if f["bh_honeypot"] == 0 else float(rng.random() < 0.5)
    f["bh_no_assets"] = float(rng.random() < 0.7)
    return f


#: Shares follow the simulator's "mixed" scenario (plus the synthetic-only two).
PROFILES: tuple[Profile, ...] = (
    Profile("human_browser", 0.48, human_browser),
    Profile("human_challenge", 0.04, human_challenge, synthetic_only=True),
    Profile("googlebot_verified", 0.08, _crawler("id_search_verified", verified=True)),
    Profile("gptbot_verified", 0.08, _crawler("id_family_verified", verified=True)),
    Profile("claudebot_verified", 0.06, _crawler("id_family_verified", verified=True)),
    Profile("perplexitybot_verified", 0.05, _crawler("id_family_verified", verified=True)),
    Profile("gptbot_impersonator", 0.05, impersonator),
    Profile("bytespider", 0.04, _crawler("id_family_unverified", verified=False)),
    Profile("raw_tools", 0.06, raw_tool),
    Profile("ua_rotator", 0.04, ua_rotator),
    Profile("honeypot_scraper", 0.02, honeypot_scraper, synthetic_only=True),
)

AUTOMATED_PROFILES = frozenset(p.name for p in PROFILES if not p.name.startswith("human"))


def finalize(f: dict) -> dict:
    """Apply decide's layer gating and compute the rule score: layer 2 only
    without identity, layers 4-5 only when inconclusive, challenge last."""
    f["layer2_ran"] = float(f["id_none"] == 1)
    if not f["layer2_ran"]:
        f["ua_raw_tool"] = f["ip_datacenter"] = -1.0
    s = rule_score_l13(f)
    late = f["id_none"] == 1 and s < 60
    f["late_ran"] = float(late)
    if late:
        s = _clamp(s + late_points(f))
        if not f["ja4_present"]:
            f["ja4_ua_rotation"] = f["ja4_raw_tool_shape"] = f["rep_ja4_band"] = -1.0
    else:
        for k in (
            "bh_honeypot",
            "bh_honeypot_offender",
            "bh_no_assets",
            "bh_metronomic",
            "ja4_ua_rotation",
            "ja4_raw_tool_shape",
            "rep_ip_band",
            "rep_ja4_band",
        ):
            f[k] = -1.0
    if f["challenge_passed"]:
        s = _clamp(s + W["challenge_passed"])
    f["rule_score"] = float(s)
    return f


def generate(
    n: int = 20000,
    *,
    seed: int = 7,
    start: datetime | None = None,
    duration: timedelta = timedelta(hours=6),
) -> list[dict]:
    """n synthetic features-table rows, evenly spread over `duration`."""
    rng = np.random.default_rng(seed)
    start = start or datetime(2026, 1, 1)
    shares = np.array([p.share for p in PROFILES])
    picks = rng.choice(len(PROFILES), size=n, p=shares / shares.sum())
    rows = []
    for i, k in enumerate(picks):
        p = PROFILES[k]
        f = finalize(p.make(rng))
        ts = start + duration * (i / max(1, n - 1))
        rows.append(
            {
                "ts": ts.strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                "site_id": "site_synthetic",
                "request_id": f"syn-{i}",
                "feature_version": 1,
                "features": [f[name] for name in FEATURE_NAMES],
                "rule_score": int(f["rule_score"]),
                "family": p.name,
                "evidence": [],
                "shadow_score": None,
                "model_id": "",
                "sample_rate": 1.0,
                "profile": p.name,
            }
        )
    return rows
