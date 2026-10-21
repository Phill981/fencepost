"""Legal documents (imprint, terms, privacy × de/en), consents and the company profile.

Storage: ``legal_documents`` (models.LegalDocument). Every document has one
editable draft per locale and a history of published versions; a publish
writes BOTH locales under one version string (``YYYY-MM-DD``, ``.2``, ``.3``
for a second publish on one day), so a consent names one version whatever
the language it was read in. The first published version is the dashboard's
bundled text (``legal_seed.json``, generated from
apps/dashboard/src/lib/legal by its live.test.ts) and is inserted on first
use — a fresh database therefore serves exactly what the website bundles.

Bodies are the dashboard's structured ``LegalDoc`` JSON (title, lead,
sections of ``p``/``list``/``rows``/``note`` blocks; inline Markdown-ish
``**bold**``, ``code`` and ``[label](href)``) rather than Markdown: the
website's ``LegalPage.svelte`` renders that structure directly, section ids
stay stable anchors across languages, and the ``rows`` tables of the
Impressum have no Markdown equivalent. ``{{key}}`` placeholders are filled
from the company profile when served.

``current_version(document)`` keeps the synchronous signature the
registration flow calls; it reads a per-process cache that
:func:`refresh_versions` fills (startup, every publish, every
``needs_reaccept``). Until then it answers the seed version.
"""

import ipaddress
import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.db import utcnow
from fencepost_control.models import (
    CONSENT_DOCUMENTS,
    DRAFT_VERSION,
    LEGAL_DOCUMENTS,
    LEGAL_LOCALES,
    CompanyProfile,
    LegalConsent,
    LegalDocument,
    User,
)
from fencepost_control.services.security import sha256_hex

SEED_PATH = Path(__file__).resolve().parents[1] / "legal_seed.json"
CONSENT_SOURCES = ("signup", "reaccept", "github")
MAX_BODY_BYTES = 200_000
MAX_TEXT = 20_000
BLOCK_TYPES = ("p", "list", "rows", "note")


#: The change note of the bundled first version, in the document's language.
FIRST_SUMMARY = {
    "en": "First published version (the texts bundled with the website).",
    "de": "Erste veröffentlichte Fassung (die mit der Website ausgelieferten Texte).",
}


class LegalError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@lru_cache(maxsize=1)
def seed() -> dict[str, Any]:
    return json.loads(SEED_PATH.read_text(encoding="utf-8"))


def seed_version() -> str:
    return seed()["version"]


def company_defaults() -> dict[str, str]:
    return dict(seed()["company"])


COMPANY_KEYS: tuple[str, ...] = tuple(seed()["company"])

_versions: dict[str, str] = {}
_company: dict[str, str] = {}


def current_version(document: str) -> str:
    """The latest published version of ``document`` (cached; seed version until loaded)."""
    return _versions.get(document) or seed_version()


def company_override() -> dict[str, str]:
    """The stored company profile of this process (email footer, cached)."""
    return dict(_company)


def version_key(version: str) -> tuple:
    """Order of version strings: ``2026-10-20`` < ``2026-10-20.2`` < ``2026-10-20.10``."""
    head, _, n = version.partition(".")
    return (head, int(n) if n.isdigit() else (1 if not n else 0))


def validate_document(document: str) -> str:
    if document not in LEGAL_DOCUMENTS:
        raise LegalError("Unknown document", 404)
    return document


def validate_locale(locale: str) -> str:
    if locale not in LEGAL_LOCALES:
        raise LegalError("Unknown locale", 404)
    return locale


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise LegalError(f"{where}: text expected")
    if len(value) > MAX_TEXT:
        raise LegalError(f"{where}: longer than {MAX_TEXT} characters")
    return _links(value, where)


_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_SAFE_HREF = re.compile(r"(https://[^/]|mailto:[^/]|#|/(?!/)|/$)", re.IGNORECASE)
_UNSAFE_HREF_CHARS = re.compile(r"[\x00-\x20\\\x7f]")
_PLACEHOLDER_HREF = re.compile(r"mailto:\{\{\w+\}\}")


def safe_href(href: str) -> bool:
    """https, mailto, an anchor or a site path (as ``safeHref`` in the dashboard)."""
    return not _UNSAFE_HREF_CHARS.search(href) and bool(_SAFE_HREF.match(href))


def _links(value: str, where: str) -> str:
    """Refuse ``[label](href)`` links the website would not render as links.

    A company value lands in a link target only as ``mailto:{{key}}``; any other
    placeholder in a target could turn into ``javascript:`` or ``//host``.
    """
    for m in _LINK.finditer(value):
        href = m.group(2)
        if "{{" in href:
            if not _PLACEHOLDER_HREF.fullmatch(href):
                raise LegalError(
                    f"{where}: link target {href!r} takes a placeholder only as mailto:{{{{key}}}}"
                )
        elif not safe_href(href):
            raise LegalError(
                f"{where}: link target {href!r} must be https:, mailto:, # or a path on this site"
            )
    return value


def validate_body(body: Any) -> dict[str, Any]:
    """The ``LegalDoc`` shape, nothing else (the website renders it as is)."""
    if not isinstance(body, dict):
        raise LegalError("body: object expected")
    if len(json.dumps(body)) > MAX_BODY_BYTES:
        raise LegalError("body: too large")
    sections = body.get("sections")
    if not isinstance(sections, list) or not sections:
        raise LegalError("body: at least one section")
    out_sections = []
    ids: set[str] = set()
    for i, sec in enumerate(sections):
        if not isinstance(sec, dict):
            raise LegalError(f"section {i + 1}: object expected")
        sid = _text(sec.get("id"), f"section {i + 1} id")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,60}", sid):
            raise LegalError(f"section {i + 1}: id must be lowercase letters, digits, dashes")
        if sid in ids:
            raise LegalError(f"section {i + 1}: id {sid!r} used twice")
        ids.add(sid)
        blocks = sec.get("blocks")
        if not isinstance(blocks, list):
            raise LegalError(f"section {sid}: blocks expected")
        out_blocks = []
        for j, blk in enumerate(blocks):
            where = f"section {sid}, block {j + 1}"
            kind = blk.get("type") if isinstance(blk, dict) else None
            if kind in ("p", "note"):
                out_blocks.append({"type": kind, "text": _text(blk.get("text"), where)})
            elif kind == "list":
                items = blk.get("items")
                if not isinstance(items, list):
                    raise LegalError(f"{where}: items expected")
                out_blocks.append({"type": "list", "items": [_text(x, where) for x in items]})
            elif kind == "rows":
                rows = blk.get("rows")
                if not isinstance(rows, list) or not all(
                    isinstance(r, list) and len(r) == 2 for r in rows
                ):
                    raise LegalError(f"{where}: rows of [label, value] expected")
                out_blocks.append(
                    {"type": "rows", "rows": [[_text(a, where), _text(b, where)] for a, b in rows]}
                )
            else:
                raise LegalError(f"{where}: type must be one of {', '.join(BLOCK_TYPES)}")
        out_sections.append(
            {
                "id": sid,
                "heading": _text(sec.get("heading"), f"section {sid}"),
                "blocks": out_blocks,
            }
        )
    return {
        "title": _text(body.get("title"), "title"),
        "lead": _text(body.get("lead"), "lead"),
        "sections": out_sections,
    }


def fill_company(value: Any, company: dict[str, str]) -> Any:
    """``{{key}}`` placeholders → company values, recursively (unknown keys stay)."""
    if isinstance(value, str):
        return re.sub(r"\{\{(\w+)\}\}", lambda m: company.get(m.group(1), m.group(0)), value)
    if isinstance(value, list):
        return [fill_company(v, company) for v in value]
    if isinstance(value, dict):
        return {k: fill_company(v, company) for k, v in value.items()}
    return value


# --- reads --------------------------------------------------------------------


async def ensure_seeded(db: AsyncSession) -> None:
    """Insert the bundled texts as the first published version where nothing is published."""
    have = set(
        (
            await db.execute(
                select(LegalDocument.document, LegalDocument.locale)
                .where(LegalDocument.status == "published")
                .distinct()
            )
        ).all()
    )
    data = seed()
    missing = [(d, loc) for d in LEGAL_DOCUMENTS for loc in LEGAL_LOCALES if (d, loc) not in have]
    if not missing:
        return
    now = utcnow()
    for document, locale in missing:
        db.add(
            LegalDocument(
                document=document,
                locale=locale,
                version=data["version"],
                status="published",
                body=data["documents"][document][locale],
                summary_of_changes=FIRST_SUMMARY.get(locale, FIRST_SUMMARY["en"]),
                material_change=False,
                effective_at=datetime.fromisoformat(data["version"]),
                published_at=now,
            )
        )
    try:
        await db.commit()
    except IntegrityError:  # seeded concurrently
        await db.rollback()


async def latest_published(
    db: AsyncSession, document: str, locale: str | None = None
) -> LegalDocument | None:
    q = select(LegalDocument).where(
        LegalDocument.document == document, LegalDocument.status == "published"
    )
    if locale:
        q = q.where(LegalDocument.locale == locale)
    rows = list((await db.scalars(q)).all())
    return max(rows, key=lambda r: version_key(r.version)) if rows else None


async def published_versions(db: AsyncSession, document: str) -> list[LegalDocument]:
    rows = (
        await db.scalars(
            select(LegalDocument).where(
                LegalDocument.document == document, LegalDocument.status == "published"
            )
        )
    ).all()
    return sorted(rows, key=lambda r: (version_key(r.version), r.locale), reverse=True)


async def draft(db: AsyncSession, document: str, locale: str) -> LegalDocument | None:
    return await db.scalar(
        select(LegalDocument).where(
            LegalDocument.document == document,
            LegalDocument.locale == locale,
            LegalDocument.version == DRAFT_VERSION,
        )
    )


async def refresh_versions(db: AsyncSession) -> dict[str, str]:
    await ensure_seeded(db)
    for document in LEGAL_DOCUMENTS:
        row = await latest_published(db, document)
        if row is not None:
            _versions[document] = row.version
    return dict(_versions)


async def current_version_db(db: AsyncSession, document: str) -> str:
    await ensure_seeded(db)
    row = await latest_published(db, document)
    return row.version if row else seed_version()


async def load_company(db: AsyncSession) -> dict[str, str]:
    row = await db.get(CompanyProfile, "default")
    data = {k: v for k, v in ((row.data if row else None) or {}).items() if k in COMPANY_KEYS}
    _company.clear()
    _company.update({k: v for k, v in data.items() if isinstance(v, str) and v.strip()})
    return data


async def company(db: AsyncSession) -> dict[str, str]:
    """The profile over the bundled defaults (what the website shows)."""
    stored = await load_company(db)
    out = company_defaults()
    out.update({k: v for k, v in stored.items() if isinstance(v, str) and v.strip()})
    return out


async def public_document(db: AsyncSession, document: str, locale: str) -> dict[str, Any]:
    await ensure_seeded(db)
    row = await latest_published(db, document, locale)
    if row is None:
        raise LegalError("Not published", 404)
    return {
        "document": document,
        "locale": locale,
        "version": row.version,
        "effective_at": _iso(row.effective_at),
        "published_at": _iso(row.published_at),
        "body": fill_company(row.body, await company(db)),
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() + "Z" if value else None


# --- writes (admin panel) -----------------------------------------------------


async def save_draft(
    db: AsyncSession, document: str, locale: str, body: Any, actor: str
) -> LegalDocument:
    clean = validate_body(body)
    row = await draft(db, document, locale)
    if row is None:
        row = LegalDocument(document=document, locale=locale, version=DRAFT_VERSION, status="draft")
        db.add(row)
    row.body = clean
    row.updated_by = actor
    row.updated_at = utcnow()
    await db.flush()
    return row


async def discard_draft(db: AsyncSession, document: str, locale: str) -> bool:
    result = await db.execute(
        delete(LegalDocument).where(
            LegalDocument.document == document,
            LegalDocument.locale == locale,
            LegalDocument.version == DRAFT_VERSION,
        )
    )
    return bool(result.rowcount)


async def _next_version(db: AsyncSession, document: str, now: datetime) -> str:
    day = now.strftime("%Y-%m-%d")
    taken = set(
        (
            await db.scalars(
                select(LegalDocument.version).where(
                    LegalDocument.document == document, LegalDocument.version.like(f"{day}%")
                )
            )
        ).all()
    )
    if day not in taken:
        return day
    n = 2
    while f"{day}.{n}" in taken:
        n += 1
    return f"{day}.{n}"


async def publish(
    db: AsyncSession,
    document: str,
    *,
    summary: dict[str, str],
    material_change: bool,
    effective_at: datetime | None,
    actor_id: str,
) -> str:
    """Publish the drafts (a locale without a draft keeps its text) as one new version.

    ``summary``: the summary of changes per locale; one language is enough
    (the other locale gets the same text).
    """
    await ensure_seeded(db)
    drafts = {loc: await draft(db, document, loc) for loc in LEGAL_LOCALES}
    if not any(drafts.values()):
        raise LegalError("Nothing to publish: no draft", 409)
    texts = {loc: (summary.get(loc) or "").strip() for loc in LEGAL_LOCALES}
    if not any(texts.values()):
        raise LegalError("A summary of changes is required")
    if any(len(t) > 4000 for t in texts.values()):
        raise LegalError("The summary is longer than 4000 characters")
    fallback = next(t for t in texts.values() if t)
    now = utcnow()
    version = await _next_version(db, document, now)
    for locale in LEGAL_LOCALES:
        source = drafts[locale] or await latest_published(db, document, locale)
        db.add(
            LegalDocument(
                document=document,
                locale=locale,
                version=version,
                status="published",
                body=source.body,
                summary_of_changes=texts[locale] or fallback,
                material_change=material_change,
                effective_at=effective_at or now,
                published_at=now,
                published_by=actor_id,
            )
        )
        if drafts[locale] is not None:
            await db.delete(drafts[locale])
    await db.flush()
    _versions[document] = version
    return version


async def save_company(db: AsyncSession, data: dict[str, Any], actor: str) -> dict[str, str]:
    clean: dict[str, str] = {}
    for key, value in data.items():
        if key not in COMPANY_KEYS:
            raise LegalError(f"Unknown company field {key!r}")
        if not isinstance(value, str) or len(value) > 500:
            raise LegalError(f"{key}: text of at most 500 characters expected")
        # Filled into the texts as is: no link markup of its own.
        if "](" in value:
            raise LegalError(f"{key}: link markup is not allowed in company values")
        if value.strip():
            clean[key] = value.strip()
    row = await db.get(CompanyProfile, "default")
    if row is None:
        row = CompanyProfile(id="default")
        db.add(row)
    row.data = clean
    row.updated_by = actor
    row.updated_at = utcnow()
    await db.flush()
    _company.clear()
    _company.update(clean)
    return clean


# --- consents -----------------------------------------------------------------


def ip_prefix(ip: str | None) -> str | None:
    """The /24 (IPv4) or /48 (IPv6) network of ``ip`` — never the address itself."""
    if not ip:
        return None
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return None
    bits = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{bits}", strict=False))


async def latest_material(db: AsyncSession, document: str) -> LegalDocument | None:
    rows = (
        await db.scalars(
            select(LegalDocument).where(
                LegalDocument.document == document,
                LegalDocument.status == "published",
                LegalDocument.material_change.is_(True),
            )
        )
    ).all()
    return max(rows, key=lambda r: version_key(r.version)) if rows else None


async def accepted_versions(db: AsyncSession, user_id: str) -> dict[str, list[str]]:
    rows = (
        await db.execute(
            select(LegalConsent.document, LegalConsent.version).where(
                LegalConsent.user_id == user_id
            )
        )
    ).all()
    out: dict[str, list[str]] = {}
    for document, version in rows:
        out.setdefault(document, []).append(version)
    return out


async def needs_reaccept(db: AsyncSession, user: User) -> list[str]:
    """Consent documents with a material change the user has not accepted yet.

    A user is asked when the latest version published with ``material_change``
    is newer than every version they accepted (or they accepted none).
    """
    await refresh_versions(db)
    accepted = await accepted_versions(db, user.id)
    pending = []
    for document in CONSENT_DOCUMENTS:
        material = await latest_material(db, document)
        if material is None:
            continue
        mine = accepted.get(document, [])
        if not any(version_key(v) >= version_key(material.version) for v in mine):
            pending.append(document)
    return pending


async def record_consent(
    db: AsyncSession,
    user: User,
    document: str,
    version: str,
    *,
    source: str,
    ip: str | None,
    user_agent: str | None,
) -> LegalConsent:
    if document not in CONSENT_DOCUMENTS:
        raise LegalError("Only the terms and the privacy policy are accepted", 404)
    if source not in CONSENT_SOURCES:
        raise LegalError("Unknown consent source")
    current = await current_version_db(db, document)
    if version != current:
        raise LegalError(f"Version {version!r} is not the current one ({current})", 409)
    row = LegalConsent(
        user_id=user.id,
        document=document,
        version=version,
        accepted_at=utcnow(),
        ip_prefix=ip_prefix(ip),
        user_agent_hash=sha256_hex(user_agent) if user_agent else None,
        source=source,
    )
    db.add(row)
    await db.flush()
    return row


async def consent_count(db: AsyncSession, document: str, version: str) -> int:
    return int(
        await db.scalar(
            select(func.count())
            .select_from(LegalConsent)
            .where(LegalConsent.document == document, LegalConsent.version == version)
        )
        or 0
    )
