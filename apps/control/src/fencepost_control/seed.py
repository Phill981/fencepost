"""Seed: bot family catalog, the lab org/site/key/policy in dev, admin flags.

Run with:  uv run python -m fencepost_control.seed [--demo | --no-demo]

The catalog part is idempotent and safe on every start of a production
container. The demo part creates the public key ``fp_test_dev``, so it runs
only in the dev/test environments unless ``--demo`` asks for it explicitly;
``--no-demo`` turns it off anywhere.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import DEV_ENVIRONMENTS, Settings, get_settings
from fencepost_control.db import Base, make_engine, make_sessionmaker
from fencepost_control.models import (
    ApiKey,
    BotFamily,
    Membership,
    MgmtToken,
    Org,
    Policy,
    Site,
    User,
)
from fencepost_control.services.policy_compiler import compile_policy
from fencepost_control.services.security import sha256_hex

DEMO_KEY_SECRET = "fp_test_dev"  # dev/test key, stored hashed like any other

BOT_FAMILIES = [
    {
        "id": "googlebot",
        "operator": "Google",
        "purpose": "search_engine",
        "ua_tokens": ["Googlebot"],
        "ip_ranges": ["66.249.64.0/19"],
        "verify_method": "reverse_dns",
        "doc_url": "https://developers.google.com/search/docs/crawling-indexing/googlebot",
    },
    {
        "id": "bingbot",
        "operator": "Microsoft",
        "purpose": "search_engine",
        "ua_tokens": ["bingbot"],
        "ip_ranges": ["157.55.39.0/24"],
        "verify_method": "reverse_dns",
        "doc_url": "https://www.bing.com/webmasters/help/verify-bingbot-2195837f",
    },
    {
        "id": "gptbot",
        "operator": "OpenAI",
        "purpose": "ai_training",
        "ua_tokens": ["GPTBot"],
        "ip_ranges": ["20.171.0.0/16"],
        "verify_method": "published_ips",
        "doc_url": "https://platform.openai.com/docs/gptbot",
    },
    {
        "id": "oai-searchbot",
        "operator": "OpenAI",
        "purpose": "ai_search",
        "ua_tokens": ["OAI-SearchBot"],
        "ip_ranges": [],
        "verify_method": "published_ips",
        "doc_url": "https://platform.openai.com/docs/bots",
    },
    {
        "id": "chatgpt-user",
        "operator": "OpenAI",
        "purpose": "ai_agent",
        "ua_tokens": ["ChatGPT-User"],
        "ip_ranges": [],
        "verify_method": "published_ips",
        "doc_url": "https://platform.openai.com/docs/bots",
    },
    {
        "id": "claudebot",
        "operator": "Anthropic",
        "purpose": "ai_training",
        "ua_tokens": ["ClaudeBot"],
        "ip_ranges": [],
        "verify_method": "ua",
        "doc_url": "https://support.anthropic.com/en/articles/8896518",
    },
    {
        "id": "claude-searchbot",
        "operator": "Anthropic",
        "purpose": "ai_search",
        "ua_tokens": ["Claude-SearchBot"],
        "ip_ranges": [],
        "verify_method": "ua",
        "doc_url": "https://support.anthropic.com/en/articles/8896518",
    },
    {
        "id": "perplexitybot",
        "operator": "Perplexity",
        "purpose": "ai_search",
        "ua_tokens": ["PerplexityBot"],
        "ip_ranges": [],
        "verify_method": "published_ips",
        "doc_url": "https://docs.perplexity.ai/guides/bots",
    },
    {
        "id": "ccbot",
        "operator": "Common Crawl",
        "purpose": "ai_training",
        "ua_tokens": ["CCBot"],
        "ip_ranges": [],
        "verify_method": "ua",
        "doc_url": "https://commoncrawl.org/ccbot",
    },
    {
        "id": "bytespider",
        "operator": "ByteDance",
        "purpose": "ai_training",
        "ua_tokens": ["Bytespider"],
        "ip_ranges": [],
        "verify_method": "ua",
        "doc_url": None,
    },
    {
        "id": "google-extended",
        "operator": "Google",
        "purpose": "ai_training",
        "ua_tokens": ["Google-Extended"],
        "ip_ranges": [],
        "verify_method": "reverse_dns",
        "doc_url": "https://developers.google.com/search/docs/crawling-indexing/overview-google-crawlers",
    },
    {
        "id": "applebot-extended",
        "operator": "Apple",
        "purpose": "ai_training",
        "ua_tokens": ["Applebot-Extended"],
        "ip_ranges": [],
        "verify_method": "reverse_dns",
        "doc_url": "https://support.apple.com/en-us/119829",
    },
]


log = logging.getLogger("fencepost.seed")

_PURPOSES = {"training": "ai_training", "search": "ai_search", "agent": "ai_agent"}
_VERIFY = {"ip": "published_ips", "rdns": "reverse_dns", "wba": "web_bot_auth"}


def _bots_file() -> Path | None:
    """The canonical operator table: FENCEPOST_BOTS_FILE, else the repo copy."""
    explicit = os.environ.get("FENCEPOST_BOTS_FILE")
    candidates = [Path(explicit)] if explicit else []
    # In the monorepo this file sits at apps/control/src/fencepost_control/;
    # an installed or containerised copy has no repo above it at all.
    parents = Path(__file__).resolve().parents
    if len(parents) > 4:
        candidates.append(parents[4] / "packages" / "bots" / "bots.json")
    for path in candidates:
        if path.is_file():
            return path
    return None


def _verify_method(verify: list[str]) -> str:
    for key in ("wba", "ip", "rdns"):
        if key in verify:
            return _VERIFY[key]
    return "ua"


def catalog_from_bots_json(data: dict) -> list[dict]:
    """Map packages/bots/bots.json onto bot_families rows.

    Catalog ids are the slug after the operator prefix ("openai:gptbot" →
    "gptbot"); the dashboard's alias lookup maps event ids back onto them.
    An operator listed both as an AI family and as a search engine (Bingbot,
    Applebot) becomes a search engine, matching how the decision API
    resolves the same tie.
    """
    rows: dict[str, dict] = {}

    def row(entry: dict, purpose: str) -> dict:
        return {
            "id": entry["id"].split(":", 1)[-1].lower(),
            "operator": entry.get("operator") or entry["id"].split(":", 1)[0],
            "purpose": purpose,
            "ua_tokens": list(entry.get("ua_tokens") or []),
            "ip_ranges": list(entry.get("ip_ranges") or []),
            "verify_method": _verify_method(list(entry.get("verify") or [])),
            "doc_url": entry.get("doc_url"),
        }

    for fam in data.get("families") or []:
        purpose = _PURPOSES.get(fam.get("purpose", ""), "ai_training")
        r = row(fam, purpose)
        rows[r["id"]] = r
    for engine in data.get("search_engines") or []:
        r = row(engine, "search_engine")
        rows[r["id"]] = r  # search engine wins a shared slug
    return list(rows.values())


def bot_catalog() -> list[dict]:
    """The family catalog to seed: bots.json when reachable, else the built-in list."""
    path = _bots_file()
    if path is None:
        return BOT_FAMILIES
    try:
        rows = catalog_from_bots_json(json.loads(path.read_text()))
    except (OSError, ValueError, KeyError) as exc:
        log.warning("could not read %s (%s); seeding the built-in families", path, exc)
        return BOT_FAMILIES
    return rows or BOT_FAMILIES


async def seed_bot_families(session: AsyncSession) -> int:
    added = 0
    for fam in bot_catalog():
        if await session.get(BotFamily, fam["id"]) is None:
            session.add(BotFamily(**fam))
            added += 1
    return added


DEMO_ORG = "Demo Org"


async def seed_admins(session: AsyncSession, admin_emails) -> list[str]:
    """``is_admin`` for the FENCEPOST_ADMIN_EMAILS that already have an account."""
    granted = []
    for email in sorted(admin_emails):
        user = await session.scalar(select(User).where(User.email == email))
        if user is not None and not user.is_admin:
            user.is_admin = True
            granted.append(email)
    return granted


async def _owner(session: AsyncSession, email: str) -> User:
    user = await session.scalar(select(User).where(User.email == email))
    if user is None:
        # Proven on the first sign-in link; the account has no consent rows
        # until then, so the legal re-acceptance asks for them.
        user = User(email=email, is_admin=True)
        session.add(user)
        await session.flush()
    return user


async def seed_demo(session: AsyncSession, owner_email: str | None = None) -> dict:
    """The lab's org/site/key/policy for the simulator's traffic (idempotent).

    No demo login exists: the org's owner is ``owner_email`` (the first of
    FENCEPOST_ADMIN_EMAILS in the seed CLI) when given, else nobody until an
    owner is added. Re-running only adds a missing owner.
    """
    org = await session.scalar(select(Org).where(Org.name == DEMO_ORG))
    if org is not None:
        added = None
        if owner_email:
            user = await _owner(session, owner_email)
            if await session.get(Membership, (user.id, org.id)) is None:
                session.add(Membership(user_id=user.id, org_id=org.id, role="owner"))
                added = owner_email
        return {"skipped": True, "reason": "demo org already exists", "owner_added": added}

    # Agency: the lab (sim, e2e) demonstrates every feature.
    org = Org(name=DEMO_ORG, plan="agency", country="AT", website="demo.fencepost.dev")
    session.add(org)
    await session.flush()
    user = None
    if owner_email:
        user = await _owner(session, owner_email)
        session.add(Membership(user_id=user.id, org_id=org.id, role="owner"))

    site = Site(org_id=org.id, name="Demo Site", domains=["demo.fencepost.dev"])
    session.add(site)
    await session.flush()

    session.add(
        ApiKey(
            site_id=site.id,
            prefix=DEMO_KEY_SECRET[:12],
            hash=sha256_hex(DEMO_KEY_SECRET),
            type="test",
        )
    )

    compiled = compile_policy(
        site.id,
        1,
        {
            "default_mode": "monitor",
            "default_actions": {"ai_training": "block", "ai_search": "limit"},
            "routes": [
                {"pattern": "/blog/*", "mode": "enforce", "actions": {"ai_training": "block"}}
            ],
            "allowlist": [],
        },
    )
    session.add(
        Policy(
            site_id=site.id,
            version=1,
            compiled_json=compiled,
            created_by=user.id if user else "seed",
        )
    )

    return {
        "org": org.id,
        "owner": user.email if user else None,
        "site": site.id,
        "key": DEMO_KEY_SECRET,
    }


async def seed_mgmt_token(session: AsyncSession, secret: str) -> dict:
    """A management token for the demo org with a known secret (lab only; idempotent).

    Looks the token up by hash, so re-running the seed never creates a second
    one; the token never expires, like the demo key it sits next to.
    """
    if not secret.startswith("fpm_") or len(secret) < 20:
        return {"skipped": True, "reason": "secret must look like fpm_<16+ chars>"}
    if await session.scalar(select(MgmtToken).where(MgmtToken.hash == sha256_hex(secret))):
        return {"skipped": True, "reason": "token already exists"}
    org = await session.scalar(select(Org).where(Org.name == DEMO_ORG))
    if org is None:
        return {"skipped": True, "reason": "no demo org"}
    token = MgmtToken(
        org_id=org.id, name="testbed (seeded)", prefix=secret[:12], hash=sha256_hex(secret)
    )
    session.add(token)
    await session.flush()
    return {"org": org.id, "token": token.id}


def demo_wanted(settings: Settings, flag: bool | None) -> bool:
    """Whether to create the demo org/site/key: explicit flag, else dev/test only."""
    if flag is not None:
        return flag
    return settings.environment in DEV_ENVIRONMENTS


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m fencepost_control.seed", description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--demo",
        dest="demo",
        action="store_true",
        default=None,
        help="also create the demo org/site and the key fp_test_dev (default in dev/test)",
    )
    group.add_argument(
        "--no-demo",
        dest="demo",
        action="store_false",
        help="seed only the bot catalog (default outside dev/test)",
    )
    return parser.parse_args(argv)


async def main(argv: list[str] = ()) -> None:
    """Seed with the given CLI arguments (none = the environment decides)."""
    args = parse_args(list(argv))
    settings = get_settings()
    with_demo = demo_wanted(settings, args.demo)
    if with_demo and settings.environment not in DEV_ENVIRONMENTS:
        log.warning(
            "seeding the demo org and the public key fp_test_dev in environment %r",
            settings.environment,
        )
    engine = make_engine(settings.database_url)
    # Same rule as app startup: only create tables when the deployment asks
    # for it (SQLite dev). Where Alembic owns the schema, a create_all here
    # would add tables without recording them, the next `alembic upgrade`
    # then fails with DuplicateTable, and later migrations silently never run.
    if settings.auto_create_db:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    sessionmaker = make_sessionmaker(engine)
    async with sessionmaker() as session:
        families = await seed_bot_families(session)
        admins = sorted(getattr(settings, "admin_email_list", frozenset()))
        if with_demo:
            demo = await seed_demo(session, admins[0] if admins else None)
            # getattr: tests stub the settings with a bare namespace.
            wanted = getattr(settings, "seed_mgmt_token", "")
            token = await seed_mgmt_token(session, wanted) if wanted else None
        else:
            demo = {"skipped": True, "reason": "demo seed off"}
            token = None
        granted = await seed_admins(session, admins)
        await session.commit()
    await engine.dispose()
    print(
        f"Seeded {families} bot families; demo: {demo}; mgmt token: {token}; "
        f"admins granted: {len(granted)}"
    )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
