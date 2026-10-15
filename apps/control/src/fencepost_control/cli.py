"""Operator CLI: ``fencepost-control admin <command>`` (DPA data operations).

Runs against the configured database (FENCEPOST_DATABASE_URL), ClickHouse
stores (FENCEPOST_CLICKHOUSE_URL[_EU|_US]) and Stripe (FakeStripe without a
key), exactly like the API in api/admin.py. Every destructive command shows
what it would delete and asks you to type the id back, unless ``--yes``.
Audit entries name the actor ``operator-cli:<$USER>``.

    fencepost-control admin purge-site <site_id> [--analytics-only] [--yes]
    fencepost-control admin delete-org <org_id> [--yes]
    fencepost-control admin delete-user <email> [--delete-owned-orgs] [--yes]
    fencepost-control admin export-org <org_id> -o out.zip [--analytics]
"""

import argparse
import asyncio
import getpass
import json
import sys
from pathlib import Path

from sqlalchemy import select

from fencepost_control.config import get_settings
from fencepost_control.db import make_engine, make_sessionmaker
from fencepost_control.models import Org, Site, User
from fencepost_control.services import dataops
from fencepost_control.services.billing import make_stripe
from fencepost_control.services.clickhouse import clients_for
from fencepost_control.services.security import audit


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fencepost-control")
    top = p.add_subparsers(dest="group", required=True)
    admin = top.add_parser("admin", help="data operations (purge, delete, export)")
    sub = admin.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("purge-site", help="purge a site's analytics and delete the site")
    s.add_argument("site_id")
    s.add_argument("--analytics-only", action="store_true", help="keep the site itself")
    s.add_argument("--yes", action="store_true")

    o = sub.add_parser("delete-org", help="delete an org, its sites, keys, members, billing")
    o.add_argument("org_id")
    o.add_argument("--yes", action="store_true")

    u = sub.add_parser("delete-user", help="delete a user account")
    u.add_argument("email")
    u.add_argument("--delete-owned-orgs", action="store_true")
    u.add_argument("--yes", action="store_true")

    e = sub.add_parser("export-org", help="export an org's data (JSON or ZIP)")
    e.add_argument("org_id")
    e.add_argument("-o", "--output", required=True, help="file path; .zip writes a ZIP")
    e.add_argument("--analytics", action="store_true", help="include daily ClickHouse counts")
    return p


def _confirm(what: str, expected: str, summary: dict, yes: bool) -> bool:
    print(f"{what}:")
    print(json.dumps(summary, indent=2, default=str))
    if yes:
        return True
    typed = input(f"Type {expected!r} to confirm: ").strip()
    return typed == expected


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)
    clients = clients_for(settings.clickhouse_urls())
    stripe = make_stripe(settings)
    actor = f"operator-cli:{getpass.getuser()}"
    try:
        async with sessionmaker() as db:
            if args.cmd == "purge-site":
                site = await db.get(Site, args.site_id)
                if site is None:
                    print(f"no site {args.site_id}", file=sys.stderr)
                    return 1
                summary = {} if args.analytics_only else await dataops.site_summary(db, site)
                summary["clickhouse_region"] = site.data_region
                if not _confirm("Will delete", site.id, summary, args.yes):
                    print("aborted")
                    return 1
                receipt = await dataops.purge_site(
                    db, clients, site, actor, analytics_only=args.analytics_only
                )
            elif args.cmd == "delete-org":
                org = await db.get(Org, args.org_id)
                if org is None:
                    print(f"no org {args.org_id}", file=sys.stderr)
                    return 1
                if not _confirm("Will delete", org.id, await dataops.org_summary(db, org),
                                args.yes):
                    print("aborted")
                    return 1
                receipt = await dataops.delete_org(db, clients, stripe, org, actor)
            elif args.cmd == "delete-user":
                email = args.email.strip().lower()
                user = await db.scalar(select(User).where(User.email == email))
                if user is None:
                    print(f"no user {email}", file=sys.stderr)
                    return 1
                owned = [o.id for o in await dataops.sole_owner_orgs(db, user)]
                summary = {"user_id": user.id, "sole_owner_of": owned}
                if not _confirm("Will delete", email, summary, args.yes):
                    print("aborted")
                    return 1
                receipt = await dataops.delete_user(
                    db, clients, stripe, user, actor, delete_owned_orgs=args.delete_owned_orgs
                )
            else:
                org = await db.get(Org, args.org_id)
                if org is None:
                    print(f"no org {args.org_id}", file=sys.stderr)
                    return 1
                data = await dataops.export_org(db, clients, org, args.analytics)
                out = Path(args.output)
                if out.suffix == ".zip":
                    out.write_bytes(dataops.export_zip(data))
                else:
                    out.write_text(json.dumps(data, indent=2, default=str))
                audit(db, org.id, actor, "org.exported", org.id, {"file": out.name})
                await db.commit()
                receipt = {"written": str(out), "tables": sorted(data["tables"])}
    except dataops.DataOpsError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    finally:
        await engine.dispose()
    print(json.dumps(receipt, indent=2, default=str))
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(_parser().parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
