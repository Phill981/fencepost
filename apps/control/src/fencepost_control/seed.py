"""Dev seed: bot family catalog + demo org/user/site/key/policy.

Run with:  uv run python -m fencepost_control.seed
"""

import asyncio
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.config import get_settings
from fencepost_control.db import Base, make_engine, make_sessionmaker, utcnow
from fencepost_control.models import ApiKey, BotFamily, Membership, Org, Policy, Site, User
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


async def seed_bot_families(session: AsyncSession) -> int:
    added = 0
    for fam in BOT_FAMILIES:
        if await session.get(BotFamily, fam["id"]) is None:
            session.add(BotFamily(**fam))
            added += 1
    return added


async def seed_demo(session: AsyncSession) -> dict:
    """Create demo user/org/site/key/policy (idempotent)."""
    email = "dev@fencepost.dev"
    user = await session.scalar(select(User).where(User.email == email))
    if user:
        return {"skipped": True, "reason": "demo user already exists"}

    user = User(email=email)
    session.add(user)
    await session.flush()

    org = Org(name="Demo Org", plan="growth", trial_ends_at=utcnow() + timedelta(days=14))
    session.add(org)
    await session.flush()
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
    session.add(Policy(site_id=site.id, version=1, compiled_json=compiled, created_by=user.id))

    return {"org": org.id, "user": user.id, "site": site.id, "key": DEMO_KEY_SECRET}


async def main() -> None:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    sessionmaker = make_sessionmaker(engine)
    async with sessionmaker() as session:
        families = await seed_bot_families(session)
        demo = await seed_demo(session)
        await session.commit()
    await engine.dispose()
    print(f"Seeded {families} bot families; demo: {demo}")


if __name__ == "__main__":
    asyncio.run(main())
