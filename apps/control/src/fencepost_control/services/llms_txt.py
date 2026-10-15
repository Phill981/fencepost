"""Managed llms.txt (https://llmstxt.org): editable links + a policy-derived section.

Shape of the rendered file::

    # <title>                      (site name unless set)

    > <summary>

    ## <section>                   (editable, stored in sites.llms_json)

    - [Link title](https://…): optional note

    ## Allowed for AI              (generated from the active compiled policy)

    - **AI search and answer engines** (`ai_search`): allowed by default.
      - Blocked on: `/private/*`

The "Allowed for AI" section is rebuilt from the same compiled policy the
decision API enforces (just like the robots.txt generator), so the file never
promises AI access the policy would refuse — or vice versa. A user section
titled "Optional" (llmstxt.org's "may be skipped" marker) stays last.
"""

from typing import Any
from urllib.parse import quote, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

AUTO_SECTION_TITLE = "Allowed for AI"

MAX_TITLE = 120
MAX_SUMMARY = 1000
MAX_SECTIONS = 20
MAX_LINKS = 50
MAX_LINK_TITLE = 200
MAX_NOTE = 500
MAX_URL = 2048

#: AI categories the auto section describes, in display order.
AI_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("ai_search", "AI search and answer engines"),
    ("ai_agent", "AI agents acting for a user"),
    ("ai_training", "AI training crawlers"),
)

_ACTION_WORDS = {
    "allow": "allowed",
    "block": "blocked",
    "limit": "rate-limited",
    "cache": "served from cache",
    "tarpit": "slowed down (tarpit)",
}
_ACTION_ORDER = ("allow", "limit", "cache", "tarpit", "block")


# --------------------------------------------------------------------------
# Editable config (PUT /sites/{id}/llms)
# --------------------------------------------------------------------------

def _single_line(value: str | None, what: str) -> str | None:
    if value is None:
        return None
    if any(ch in value for ch in "\r\n\t") or any(ord(ch) < 32 for ch in value):
        raise ValueError(f"{what} must be a single line of text")
    stripped = value.strip()
    if not stripped:
        raise ValueError(f"{what} must not be blank")
    return stripped


def validate_url(url: str) -> str:
    url = url.strip()
    if len(url) > MAX_URL:
        raise ValueError(f"url must be at most {MAX_URL} characters")
    if any(ch.isspace() or ord(ch) < 32 or ch in '<>"`' for ch in url):
        raise ValueError("url must not contain spaces, control characters or <>\"`")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("url must be an absolute http(s) URL")
    return url


class LlmsLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=MAX_LINK_TITLE)
    url: str = Field(min_length=1, max_length=MAX_URL)
    note: str | None = Field(default=None, max_length=MAX_NOTE)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        return _single_line(v, "link title") or v

    @field_validator("note")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        return _single_line(v, "link note") if v is not None and v.strip() else None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        return validate_url(v)


class LlmsSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=MAX_TITLE)
    links: list[LlmsLink] = Field(default_factory=list, max_length=MAX_LINKS)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = _single_line(v, "section title") or v
        if v.lower() == AUTO_SECTION_TITLE.lower():
            raise ValueError(f"'{AUTO_SECTION_TITLE}' is generated from the policy")
        return v


class LlmsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=MAX_TITLE)
    summary: str | None = Field(default=None, max_length=MAX_SUMMARY)
    sections: list[LlmsSection] = Field(default_factory=list, max_length=MAX_SECTIONS)

    @field_validator("title")
    @classmethod
    def _title(cls, v: str | None) -> str | None:
        return _single_line(v, "title") if v is not None and v.strip() else None

    @field_validator("summary")
    @classmethod
    def _summary(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        if any(ord(ch) < 32 and ch != "\n" for ch in v):
            raise ValueError("summary must not contain control characters")
        return v.strip()


def load_config(raw: dict[str, Any] | None) -> LlmsConfig:
    """Stored JSON → config; anything unreadable degrades to the defaults."""
    if not raw:
        return LlmsConfig()
    try:
        return LlmsConfig.model_validate(raw)
    except ValueError:
        return LlmsConfig()


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def _md_text(text: str) -> str:
    """Escape the characters that would break a markdown link label / list item."""
    return text.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def _md_url(url: str) -> str:
    return url.replace("(", "%28").replace(")", "%29")


def _code(pattern: str) -> str:
    return f"`{pattern.replace('`', '')}`"


def _route_actions(compiled: dict[str, Any], category: str) -> dict[str, list[str]]:
    """action → route patterns where the route rule sets ``category`` explicitly."""
    default_mode = compiled.get("default_mode", "monitor")
    out: dict[str, list[str]] = {}
    for route in compiled.get("routes") or []:
        action = (route.get("actions") or {}).get(category)
        if not action:
            continue
        label = _code(str(route.get("pattern", "")))
        if route.get("mode") == "monitor" and default_mode != "monitor":
            label += " (monitor only, not enforced)"
        out.setdefault(action, []).append(label)
    return out


def _examples(families: list[Any], category: str, limit: int = 5) -> str:
    tokens = sorted(
        {tok for fam in families if fam.purpose == category for tok in (fam.ua_tokens or [])[:1]}
    )
    if not tokens:
        return ""
    shown = ", ".join(tokens[:limit])
    return f" Known crawlers include {shown}{', …' if len(tokens) > limit else ''}."


def policy_section(compiled: dict[str, Any] | None, families: list[Any]) -> list[str]:
    """Lines for the auto "Allowed for AI" section, mirroring the compiled policy."""
    lines = [f"## {AUTO_SECTION_TITLE}", ""]
    if not compiled:
        lines += [
            "- No access policy has been published for this site yet, so no AI-specific "
            "rules are in effect.",
            "",
        ]
        return lines

    version = compiled.get("version")
    mode = compiled.get("default_mode", "monitor")
    intro = f"Generated by Fencepost from the site's active access policy (v{version})."
    if mode == "monitor":
        intro += (
            " The policy runs in monitor mode: these rules are recorded, not yet enforced."
        )
    lines += [intro, ""]

    defaults = compiled.get("default_actions") or {}
    for category, label in AI_CATEGORIES:
        default = defaults.get(category, "allow")
        lines.append(
            f"- **{label}** (`{category}`): {_ACTION_WORDS.get(default, default)} by default."
            f"{_examples(families, category)}"
        )
        per_route = _route_actions(compiled, category)
        for action in _ACTION_ORDER:
            patterns = per_route.get(action)
            if patterns and action != default:
                word = _ACTION_WORDS[action]
                lines.append(f"  - {word[0].upper()}{word[1:]} on: {', '.join(patterns)}")

    overrides = compiled.get("family_actions") or {}
    if overrides:
        shown = "; ".join(
            f"{_code(fam)} {_ACTION_WORDS.get(act, act)}" for fam, act in sorted(overrides.items())
        )
        lines.append(f"- Per-crawler overrides (take precedence over the rules above): {shown}.")
    lines.append("")
    return lines


def render_llms_txt(
    site_name: str,
    domains: list[str] | None,
    config: LlmsConfig,
    compiled: dict[str, Any] | None,
    families: list[Any],
) -> str:
    title = config.title or site_name
    summary = config.summary or (
        f"Key pages of {site_name} for language models, and the AI access rules "
        "this site enforces."
    )
    lines = [f"# {title}", ""]
    lines += [f"> {line}".rstrip() for line in summary.splitlines()]
    lines.append("")

    def section_lines(section: LlmsSection) -> list[str]:
        out = [f"## {section.title}", ""]
        for link in section.links:
            item = f"- [{_md_text(link.title)}]({_md_url(link.url)})"
            if link.note:
                item += f": {link.note}"
            out.append(item)
        out.append("")
        return out

    regular = [s for s in config.sections if s.title.lower() != "optional"]
    optional = [s for s in config.sections if s.title.lower() == "optional"]
    for section in regular:
        lines += section_lines(section)

    auto = policy_section(compiled, families)
    if domains:
        auto.insert(-1, f"- [robots.txt](https://{quote(domains[0], safe='.-:')}/robots.txt): "
                    "crawler rules generated from the same policy.")
    lines += auto

    for section in optional:
        lines += section_lines(section)
    return "\n".join(lines).rstrip("\n") + "\n"
