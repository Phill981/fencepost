"""Weak labelling function.

There is no ground truth for "was this request automated?". Until there is
(chargeback-style feedback, customer reports, a curated review queue), labels
come from the high-confidence outcomes of the rule layers themselves. That is
what this module encodes — explicitly, in one pure function, so it can be
tested, reviewed and changed in one place.

1 = automated, 0 = human, None = unlabelled (excluded from training).

Positives, in precedence order:
  impersonator      UA claims a bot family with published ranges, IP outside them.
  honeypot          the request (or this IP in the last hour) hit a honeypot route.
  raw_tool          UA is a raw HTTP tool (curl, python-requests, Scrapy, ...).
  verified_crawler  identity verified by IP ranges or Web Bot Auth. Labelled
                    "automated", NOT "bad": the model scores automation, policy
                    decides what to do about it.
Negatives:
  challenge_human   solved the client challenge AND layers 4-5 ran with no
                    behavioural, JA4 or reputation hit.
  browser_like      (weak tier, on by default, --no-weak-negatives disables):
                    no declared identity, layers 4-5 ran clean, full browser
                    header set, not a datacenter IP, not a raw tool, low rate.

Known biases — read before trusting any metric computed on these labels:
  * Circularity. Every label is a function of features the model also sees
    (and of evidence the rule score already counts). A model trained on them
    mostly re-learns the rules; high agreement with these labels proves the
    pipeline works, not that the model detects anything. --drop-label-features
    removes the label-defining columns from training to measure how much is
    left without them (rule_score still leaks most of it).
  * Selection bias. The interesting traffic — the unsure band, UA rotators,
    residential-proxy scrapers — is exactly what stays unlabelled. The model
    is never trained on the cases it would be most useful for, and metrics on
    labelled rows say nothing about them.
  * Positive mix. Verified crawlers and impersonators dominate the positives;
    "automated" therefore leans towards "looks like a declared bot".
  * browser_like negatives are the rules' own "human" band. A scraper that
    sends browser headers from a residential IP at a low rate is labelled
    human. challenge_human is better but only exists on sites with the
    challenge on, i.e. it over-represents those sites and routes.
  * --negatives-ignore bh_no_assets (lab only) widens browser_like to
    clients that fetch no assets — i.e. to exactly the scrapers that flag is
    meant to catch. It exists because the simulator's humans fetch no assets.
  * Detector availability. A layer that was not configured (no Redis → no
    reputation) reads as "ran, no hit", which inflates browser_like.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .features import FEATURE_NAMES, INDEX

POSITIVE_SOURCES = ("impersonator", "honeypot", "raw_tool", "verified_crawler")
NEGATIVE_SOURCES = ("challenge_human", "browser_like")

#: Features the labelling function reads directly. --drop-label-features
#: trains without them (rule_score stays: it is the baseline being compared).
LABEL_FEATURES = (
    "id_spoofed",
    "bh_honeypot",
    "bh_honeypot_offender",
    "ua_raw_tool",
    "verified",
    "id_family_verified",
    "id_search_verified",
    "wba_status",
    "challenge_passed",
)


@dataclass(frozen=True)
class Label:
    y: int | None
    source: str


#: Soft behavioural flags that --negatives-ignore may waive for negatives.
#: Lab workaround: the simulator's humans never fetch js/css/img, so every one
#: of them trips bh_no_assets and the lab has no negatives at all otherwise.
IGNORABLE = frozenset({"bh_no_assets", "bh_metronomic"})


def _clean_late_layers(f: Mapping[str, float], ignore: frozenset[str] = frozenset()) -> bool:
    """Layers 4-5 ran and produced no automation evidence (minus `ignore`)."""
    return (
        f["late_ran"] == 1
        and f["bh_honeypot"] == 0
        and f["bh_honeypot_offender"] == 0
        and ("bh_no_assets" in ignore or f["bh_no_assets"] == 0)
        and ("bh_metronomic" in ignore or f["bh_metronomic"] == 0)
        and f["ja4_ua_rotation"] != 1
        and f["ja4_raw_tool_shape"] != 1
        and f["rep_ip_band"] <= 0
        and f["rep_ja4_band"] <= 0
    )


def label(
    f: Mapping[str, float], *, weak_negatives: bool = True, ignore: frozenset[str] = frozenset()
) -> Label:
    """Label one feature vector (a name → value mapping). `ignore` waives
    soft behavioural flags (IGNORABLE) for the negative tiers only."""
    if not ignore <= IGNORABLE:
        raise ValueError(f"only {sorted(IGNORABLE)} may be ignored, got {sorted(ignore)}")
    if f["id_spoofed"] == 1:
        return Label(1, "impersonator")
    if f["bh_honeypot"] == 1 or f["bh_honeypot_offender"] == 1:
        return Label(1, "honeypot")
    if f["ua_raw_tool"] == 1:
        return Label(1, "raw_tool")
    if (
        f["verified"] == 1
        or f["id_family_verified"] == 1
        or f["id_search_verified"] == 1
        or f["wba_status"] == 1
    ):
        return Label(1, "verified_crawler")

    clean = _clean_late_layers(f, ignore)
    if f["challenge_passed"] == 1 and clean:
        return Label(0, "challenge_human")
    if (
        weak_negatives
        and clean
        and f["id_none"] == 1
        and f["ip_datacenter"] == 0
        and f["ua_raw_tool"] == 0
        and f["hdr_no_accept"] == 0
        and f["hdr_no_accept_language"] == 0
        and f["rate_bucket"] == 0
    ):
        return Label(0, "browser_like")
    return Label(None, "unlabelled")


def label_vector(
    x: Sequence[float], *, weak_negatives: bool = True, ignore: frozenset[str] = frozenset()
) -> Label:
    """label() for a positional v1 vector."""
    f = {n: float(x[INDEX[n]]) for n in FEATURE_NAMES}
    return label(f, weak_negatives=weak_negatives, ignore=ignore)
