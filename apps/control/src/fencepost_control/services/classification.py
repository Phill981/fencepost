"""How a raw request event becomes one of the dashboard's five traffic classes.

This module is the single source of truth for the mapping. The SQL used by the
dashboard-compat API never classifies in ClickHouse: it groups events by
(family, verified, score < HUMAN_SCORE_MAX) and the Python side classifies each
group with :func:`classify_event`, so SQL and Python can never disagree.

Dashboard verdict classes (apps/dashboard/src/lib/types.ts `Verdict`):
  human | verified_search | verified_ai_crawler | unverified_automation | unknown
"""

VERDICT_CLASSES = (
    "human",
    "verified_search",
    "verified_ai_crawler",
    "unverified_automation",
    "unknown",
)

#: Events with no recognised family and an automation score below this are humans.
HUMAN_SCORE_MAX = 20

#: Family values that mean "no family was recognised".
_NO_FAMILY = ("", "unknown", "-", "none")

#: Catalog purpose → dashboard policy group (types.ts `FamilyGroup`).
PURPOSE_TO_GROUP = {
    "search_engine": "search_engine",
    "ai_training": "ai_training",
    "ai_search": "ai_search",
    "ai_agent": "ai_agent",
}

#: Catalog purpose → dashboard `Family.purpose` ('training' | 'search' | 'agent').
PURPOSE_TO_DASHBOARD = {
    "search_engine": "search",
    "ai_training": "training",
    "ai_search": "search",
    "ai_agent": "agent",
}

FAMILY_GROUPS = (
    "search_engine",
    "ai_training",
    "ai_search",
    "ai_agent",
    "unverified_automation",
    "unknown",
)


def classify_event(family: str, verified: bool, score: int, purpose: str | None) -> str:
    """Classify one event (or one grouped slice of events) into a dashboard verdict.

    The product rules, in order:

    1. family known + verified   → ``verified_search`` when the catalog purpose is
       ``search_engine``, otherwise ``verified_ai_crawler`` (training/search/agent
       crawlers are all "verified AI" on the dashboard).
    2. family present, unverified → ``unverified_automation`` (raw tools like
       scrapy/curl land here too: they carry a family label but never verify).
    3. no family and score < HUMAN_SCORE_MAX → ``human``.
    4. everything else → ``unknown``.

    ``purpose`` is the bot-catalog purpose for ``family`` (None when the family is
    not in the catalog); an unknown-purpose verified family counts as an AI crawler.
    """
    fam = (family or "").strip().lower()
    if fam in _NO_FAMILY:
        return "human" if score < HUMAN_SCORE_MAX else "unknown"
    if verified:
        return "verified_search" if purpose == "search_engine" else "verified_ai_crawler"
    return "unverified_automation"


def group_for_event(family: str, verified: bool, score: int, purpose: str | None) -> str:
    """The policy family-group an event belongs to (types.ts `FamilyGroup`)."""
    verdict = classify_event(family, verified, score, purpose)
    if verdict == "verified_search":
        return "search_engine"
    if verdict == "verified_ai_crawler":
        return PURPOSE_TO_GROUP.get(purpose or "", "ai_training")
    if verdict == "unverified_automation":
        return "unverified_automation"
    return "unknown"


def is_automated(verdict_class: str) -> bool:
    """Everything that is not a human is automated traffic."""
    return verdict_class != "human"
