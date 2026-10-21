"""Error texts carry stable codes (errors.py) that the dashboard translates."""

import ast
import json
import os
from pathlib import Path

import pytest

from fencepost_control.errors import MESSAGES, PARAM_WORDS, STRUCTURAL, coded, identify

SRC = Path(__file__).parents[1] / "src" / "fencepost_control"
CODES_JSON = (
    Path(__file__).parents[3] / "apps" / "dashboard" / "src" / "lib" / "i18n" / "server-codes.json"
)

#: Error classes whose message ends up as an HTTP ``detail``.
ERROR_CLASSES = {
    "HTTPException",
    "TeamError",
    "AlertConfigError",
    "LinkError",
    "SignupError",
    "su.SignupError",
    "RadarError",
    "RegionError",
    "BroadcastError",
    "SavedFilterError",
    "LegalError",
    "FakeStripeError",
    "DataOpsError",
    "EmailChangeError",
    "_refuse",
    "PrefixError",
}

#: Refusals left without a code on purpose: machine callers (decide, metrics,
#: webhooks, the management API's policy endpoints), developer-facing
#: validation, and texts that quote a provider's error.
UNCODED_FILES = {
    "api/internal.py",
    "api/metrics.py",
    "api/events.py",
    "api/policies.py",
    "api/public.py",  # the code is in the dict detail already (radar)
    "middleware.py",  # CSRF refusals carry code "csrf" themselves
}
#: f-strings whose fixed words depend on a branch: each variant has its own code.
VARIANTS = {
    "Only {} can {}.": ["Only owners can x.", "Only admins and owners can x."],
}
UNCODED = {
    "Invalid internal token",
    "Cross-origin request refused",
    "Invalid webhook payload/signature",
    "ClickHouse query failed",
    "Unknown site ids: {}",
    "No such {}: '{}'",
    "No such invoice: '{}'",
    "Stripe refused to cancel the subscription: {}",
    "ClickHouse ({}) refused the purge of {}: {}",
    "ClickHouse ({}) refused the request: {}",
    "unknown range {}",
    "unknown granularity {}",
    "granularity {} is coarser than range {}; use granularity=hour",
    "query is limited to {} characters",
    "query is not a valid query string",
    "unknown filter key {}",
    "filter key {} given twice",
    "{} must be an integer",
    "{}: text expected",
    "{}: longer than {} characters",
    "body: object expected",
    "body: too large",
    "body: at least one section",
    "section {}: object expected",
    "section {}: id must be lowercase letters, digits, dashes",
    "section {}: id {} used twice",
    "section {}: blocks expected",
    "{}: items expected",
    "{}: type must be one of {}",
    "{}: rows of [label, value] expected",
    "{}: link target {} takes a placeholder only as mailto:{{key}}",
    "{}: link target {} must be https:, mailto:, # or a path on this site",
    "{}: link markup is not allowed in company values",
    "Choose one of: {}.",  # SignupError(field, f"invalid_{field}", ...) — matched as choose_one_of
}


def _text(node: ast.AST) -> str | None:
    """A literal message; f-string fields become ``{}``."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        out = []
        for v in node.values:
            out.append(v.value if isinstance(v, ast.Constant) else "{}")
        return "".join(out)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _text(node.left), _text(node.right)
        return a + b if a is not None and b is not None else None
    return None


def _messages() -> list[tuple[str, int, str]]:
    found = []
    for path in sorted(SRC.rglob("*.py")):
        rel = str(path.relative_to(SRC))
        if rel in UNCODED_FILES:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = ast.unparse(node.func)
            if name not in ERROR_CLASSES:
                continue
            args = [kw.value for kw in node.keywords if kw.arg == "detail"] + list(node.args)
            for arg in args:
                text = _text(arg)
                # SignupError / LinkError / RadarError / _refuse: the message is the last string.
                if text is not None and " " in text:
                    found.append((rel, node.lineno, text))
    return found


def _example(template: str) -> str:
    return template.replace("{}", "x1")


def test_every_user_facing_refusal_has_a_code():
    missing = [
        f"{rel}:{line}: {text}"
        for rel, line, text in _messages()
        if text not in UNCODED
        and text not in VARIANTS
        and identify(_example(text)) is None
    ]
    for text, examples in VARIANTS.items():
        missing += [f"{text} → {e}" for e in examples if identify(e) is None]
    assert missing == [], "add these to errors.MESSAGES (or UNCODED):\n" + "\n".join(missing)


def test_identify_extracts_params_and_prefers_the_longer_template():
    assert identify("Site not found") == ("site_not_found", {})
    assert identify("Unknown data region 'xx'") == ("unknown_region", {"region": "xx"})
    assert identify("Unknown data region 'xx'. Choose one of: eu, us.") == (
        "unknown_region_choose",
        {"region": "xx", "regions": "eu, us"},
    )
    assert identify("Only admins and owners can see invites.") == (
        "only_admins",
        {"what": "see invites"},
    )
    assert identify("Something else entirely") is None
    assert coded({"code": "expired", "message": "This sign-in link has expired."}) == {
        "code": "link_expired"
    }
    assert coded(["not", "a", "message"]) == {}


def test_templates_are_unique_and_codes_are_snake_case():
    assert len(set(MESSAGES.values())) == len(MESSAGES)
    for code in [*MESSAGES, *STRUCTURAL]:
        assert code.replace("_", "").isalnum() and code.islower(), code


async def test_handler_adds_code_and_keeps_the_english_detail(client, session_user):
    resp = await client.get("/api/v1/orgs/org_missing/sites")
    body = resp.json()
    assert resp.status_code in (403, 404)
    assert isinstance(body["detail"], str) and body["code"] in MESSAGES

    bad = await client.patch("/auth/me", json={"locale": "fr"})
    assert bad.status_code == 422
    body = bad.json()
    assert isinstance(body["detail"], list)  # FastAPI's shape for API clients
    assert body["code"] == "invalid_field" and body["params"]["field"] == "locale"


async def test_handler_keeps_headers(app, client):
    from fastapi import HTTPException

    @app.get("/__teapot")
    async def teapot():
        raise HTTPException(status_code=429, detail="Too many requests. Try again later.",
                            headers={"Retry-After": "7"})

    resp = await client.get("/__teapot")
    assert resp.status_code == 429 and resp.headers["retry-after"] == "7"
    assert resp.json() == {
        "detail": "Too many requests. Try again later.",
        "code": "rate_limited",
    }


def test_dashboard_code_list_is_current():
    """apps/dashboard reads server-codes.json for its catalogue test."""
    want = {
        "codes": sorted([*MESSAGES, *STRUCTURAL, "csrf"]),
        "paramWords": sorted(PARAM_WORDS),
    }
    rendered = json.dumps(want, indent="\t", ensure_ascii=False) + "\n"
    if os.environ.get("UPDATE_SNAPSHOTS"):
        CODES_JSON.write_text(rendered, encoding="utf-8")
    assert CODES_JSON.exists(), "run with UPDATE_SNAPSHOTS=1"
    assert CODES_JSON.read_text(encoding="utf-8") == rendered


@pytest.mark.parametrize("code", sorted(MESSAGES))
def test_every_template_round_trips(code):
    template = MESSAGES[code]
    import re

    names = re.findall(r"\{(\w+)\}", template)
    example = template
    for i, n in enumerate(names):
        example = example.replace("{" + n + "}", f"v{i}x")
    assert identify(example) == (code, {n: f"v{i}x" for i, n in enumerate(names)})
