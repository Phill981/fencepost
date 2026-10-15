"""How a raw request event becomes one of the dashboard's five traffic classes.

This module is the single source of truth for the mapping. The SQL used by the
dashboard-compat API never classifies in ClickHouse: it groups events by
(family, verified, score < HUMAN_SCORE_MAX) and the Python side classifies each
group with :func:`classify_event`, so SQL and Python can never disagree.
The one exception is row filtering by class (the paged Traffic listing), which
uses :func:`class_predicate_sql`, a transcription of the same rules that the
tests check against :func:`classify_event` on a matrix of inputs.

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


# --------------------------------------------------------------------------
# The same mapping as a ClickHouse predicate (server-side traffic filtering)
# --------------------------------------------------------------------------
#
# Aggregations keep classifying in Python (above), but filtering raw rows by
# class (GET /api/v1/traffic?cls=...) has to happen in SQL so it can be paged.
# The predicate below is a line-by-line transcription of classify_event, plus
# the catalog lookup of dashboard_stats._lookup (exact key, else the segment
# after the first colon, else after the last one) so the "is the purpose
# search_engine?" step agrees too. tests/test_traffic_filters.py runs both over
# a matrix of inputs and asserts they agree.
#
# The catalog arrives as two Array(String) query parameters (never inlined):
# every catalog key, and the keys whose purpose is ``search_engine``.

#: ``family`` normalised exactly like classify_event (strip + lower).
FAMILY_NORM_SQL = "lowerUTF8(trimBoth(family))"


def _sql_str_list(values: tuple[str, ...]) -> str:
    # Server constants only (``_NO_FAMILY``); quoted defensively anyway.
    quoted = (
        "'" + v.replace("\\", "\\\\").replace("'", "\\'") + "'" for v in values
    )
    return "[" + ", ".join(quoted) + "]"


def catalog_key_sql(keys_param: str = "cat_keys") -> str:
    """The catalog key ``family`` resolves to ('' when none), as SQL."""
    f = FAMILY_NORM_SQL
    keys = f"{{{keys_param}:Array(String)}}"
    after_first = f"substring({f}, position({f}, ':') + 1)"
    after_last = f"arrayElement(splitByChar(':', {f}), -1)"
    has_colon = f"(position({f}, ':') > 0)"
    return (
        f"multiIf(has({keys}, {f}), {f}, "
        f"({has_colon} AND has({keys}, {after_first})), {after_first}, "
        f"({has_colon} AND has({keys}, {after_last})), {after_last}, '')"
    )


def class_predicate_sql(
    cls: str, keys_param: str = "cat_keys", search_param: str = "cat_search"
) -> str:
    """SQL that is true exactly when classify_event(row) == ``cls``.

    Uses the columns ``family``, ``verified`` and ``score`` of ``events`` and
    the two catalog parameters (see :func:`catalog_params`).
    """
    if cls not in VERDICT_CLASSES:
        raise ValueError(f"unknown traffic class {cls!r}")
    no_family = f"has({_sql_str_list(_NO_FAMILY)}, {FAMILY_NORM_SQL})"
    is_search = f"has({{{search_param}:Array(String)}}, {catalog_key_sql(keys_param)})"
    if cls == "human":
        return f"({no_family} AND (score < {HUMAN_SCORE_MAX}))"
    if cls == "unknown":
        return f"({no_family} AND (score >= {HUMAN_SCORE_MAX}))"
    if cls == "unverified_automation":
        return f"((NOT {no_family}) AND (verified = 0))"
    search = is_search if cls == "verified_search" else f"(NOT {is_search})"
    return f"((NOT {no_family}) AND (verified != 0) AND {search})"


def catalog_params(purposes: dict[str, str | None]) -> tuple[list[str], list[str]]:
    """(every catalog key, the keys whose purpose is search_engine), sorted.

    ``purposes`` maps a lower-case catalog key (including "operator:name"
    aliases) to its catalog purpose.
    """
    keys = sorted(purposes)
    search = sorted(k for k, p in purposes.items() if p == "search_engine")
    return keys, search
