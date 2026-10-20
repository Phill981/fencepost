"""``fencepost-control`` command line.

    fencepost-control emails list
    fencepost-control emails preview <name>|all [--out DIR] [--env] [--locale en|de|all]
    fencepost-control emails send-test <to> [--notifications]

    fencepost-control tables keygen | publish [--force] | status

    fencepost-control admin purge-site <site_id> [--analytics-only] [--yes]
    fencepost-control admin delete-org <org_id> [--yes]
    fencepost-control admin delete-user <email> [--delete-owned-orgs] [--yes]
    fencepost-control admin export-org <org_id> -o out.zip [--analytics]

``emails preview`` renders sample data through the real templates and writes
``<name>.html`` plus ``<name>.txt`` (subject on the first line) to ``--out``,
and an ``index.html`` linking them all. Nothing is ever sent.

``emails send-test`` sends one real message through the configured emailer
(apps/control/.env: FENCEPOST_RESEND_API_KEY + FENCEPOST_EMAIL_FROM, or
FENCEPOST_ALERT_FROM with ``--notifications``) and exits non-zero when Resend
refuses it. Without a key it says so and only logs the message.

``tables`` drives the table publisher (services/table_publisher.py):
``keygen`` prints a new Ed25519 key pair (FENCEPOST_TABLES_SIGNING_KEY for the
control plane, TABLES_PUBLIC_KEY for every decide), ``publish`` writes the
current bot tables + site policies to the bucket and notifies the PoPs
(``--force`` even when nothing changed), ``status`` shows the published
manifest and checks its signature against the configured key.

``admin`` runs the DPA data operations (services/dataops.py) against the
configured database (FENCEPOST_DATABASE_URL), ClickHouse stores
(FENCEPOST_CLICKHOUSE_URL[_EU|_US]) and Stripe (FakeStripe without a key),
exactly like the API in api/admin.py. Every destructive command shows what it
would delete and asks you to type the id back, unless ``--yes``. Audit entries
name the actor ``operator-cli:<$USER>``.
"""

import argparse
import asyncio
import getpass
import html
import json
import sys
from pathlib import Path

from sqlalchemy import select

from fencepost_control.config import get_settings
from fencepost_control.db import make_engine, make_sessionmaker, utcnow
from fencepost_control.emails.messages import setup_check_email
from fencepost_control.emails.render import LOCALES
from fencepost_control.emails.samples import SAMPLES, preview_settings, render_sample
from fencepost_control.models import Org, Site, User
from fencepost_control.services import dataops
from fencepost_control.services.billing import make_stripe
from fencepost_control.services.clickhouse import clients_for
from fencepost_control.services.emailer import (
    ConsoleEmailer,
    EmailDeliveryError,
    make_alert_emailer,
    make_emailer,
)
from fencepost_control.services.security import audit

# --- emails -----------------------------------------------------------------


def _write_index(out: Path, names: list[str]) -> Path:
    rows = "\n".join(
        f'<li><a href="{n}.html">{html.escape(n)}</a> · <a href="{n}.txt">text</a></li>'
        for n in names
    )
    path = out / "index.html"
    path.write_text(
        '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Fencepost emails</title>'
        '</head><body style="font-family:system-ui;margin:32px"><h1>Email previews</h1>'
        f"<ul>{rows}</ul></body></html>\n",
        encoding="utf-8",
    )
    return path


def _file_stem(name: str, locale: str) -> str:
    return name if locale == "en" else f"{name}.{locale}"


def preview(
    names: list[str], out: Path, use_env: bool, locales: tuple[str, ...] = LOCALES
) -> list[Path]:
    """English as ``<name>.html``, other languages as ``<name>.<locale>.html``."""
    settings = get_settings() if use_env else preview_settings()
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name in names:
        for locale in locales:
            mail = render_sample(name, settings, locale)
            stem = _file_stem(name, locale)
            html_path = out / f"{stem}.html"
            html_path.write_text(mail.html, encoding="utf-8")
            (out / f"{stem}.txt").write_text(f"Subject: {mail.subject}\n\n{mail.text}", "utf-8")
            written.append(html_path)
    return written


async def send_test(to: str, notifications: bool, settings=None) -> int:
    settings = settings or get_settings()
    emailer = make_alert_emailer(settings) if notifications else make_emailer(settings)
    stream = "notifications" if notifications else "transactional"
    sender = (settings.alert_from if notifications else settings.email_from) or "(none)"
    if isinstance(emailer, ConsoleEmailer):
        need = "FENCEPOST_ALERT_FROM" if notifications else "FENCEPOST_EMAIL_FROM"
        print(
            f"No Resend delivery configured for {stream} mail: set FENCEPOST_RESEND_API_KEY "
            f"and {need} in apps/control/.env. The message is only logged.",
            file=sys.stderr,
        )
    mail = setup_check_email(settings, to, sender, stream, utcnow())
    try:
        await emailer.send(to, mail.subject, mail.text, html=mail.html)
    except EmailDeliveryError as exc:
        print(f"not sent: {exc}", file=sys.stderr)
        return 1
    if isinstance(emailer, ConsoleEmailer):
        return 3
    print(f"sent {stream} test email from {sender} to {to}")
    return 0


def _emails(args: argparse.Namespace) -> int:
    if args.command == "send-test":
        return asyncio.run(send_test(args.to.strip(), args.notifications))
    if args.command == "list":
        print("\n".join(SAMPLES))
        return 0
    names = list(SAMPLES) if args.name == "all" else [args.name]
    unknown = [n for n in names if n not in SAMPLES]
    if unknown:
        print(f"unknown email {unknown[0]!r}; one of: {', '.join(SAMPLES)}", file=sys.stderr)
        return 2
    out = Path(args.out)
    locales = LOCALES if args.locale == "all" else (args.locale,)
    for path in preview(names, out, args.env, locales):
        print(path)
    if len(names) > 1:
        print(_write_index(out, [_file_stem(n, loc) for n in names for loc in locales]))
    return 0


# --- admin (DPA data operations) --------------------------------------------


def _confirm(what: str, expected: str, summary: dict, yes: bool) -> bool:
    print(f"{what}:")
    print(json.dumps(summary, indent=2, default=str))
    if yes:
        return True
    typed = input(f"Type {expected!r} to confirm: ").strip()
    return typed == expected


async def _admin(args: argparse.Namespace) -> int:
    settings = get_settings()
    engine = make_engine(settings.database_url)
    sessionmaker = make_sessionmaker(engine)
    clients = clients_for(settings.clickhouse_urls())
    stripe = make_stripe(settings)
    actor = f"operator-cli:{getpass.getuser()}"
    try:
        async with sessionmaker() as db:
            if args.command == "purge-site":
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
            elif args.command == "delete-org":
                org = await db.get(Org, args.org_id)
                if org is None:
                    print(f"no org {args.org_id}", file=sys.stderr)
                    return 1
                summary = await dataops.org_summary(db, org)
                if not _confirm("Will delete", org.id, summary, args.yes):
                    print("aborted")
                    return 1
                receipt = await dataops.delete_org(db, clients, stripe, org, actor)
            elif args.command == "delete-user":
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


# --- tables -----------------------------------------------------------------


async def _tables(args: argparse.Namespace) -> int:
    from fencepost_control.services import table_publisher as tp

    if args.command == "keygen":
        private, public = tp.generate_key()
        print("# control plane (secret):")
        print(f"FENCEPOST_TABLES_SIGNING_KEY={private}")
        print("# every decide:")
        print(f"TABLES_PUBLIC_KEY={public}")
        return 0
    settings = get_settings()
    if not tp.enabled(settings):
        print(
            "table publisher is off: set FENCEPOST_TABLES_S3_BUCKET (+ endpoint, keys)",
            file=sys.stderr,
        )
        return 2
    try:
        if args.command == "status":
            raw = await tp.s3_client(settings).get(tp.prefix(settings) + "latest.json")
            if raw is None:
                print("nothing published yet")
                return 1
            key = tp.load_signing_key(settings)
            manifest = tp.open_envelope(raw, key.public_key() if key else None)
            checked = "verified" if key else "not checked"
            print(json.dumps({**manifest, "signature": checked}, indent=2))
            return 0
        engine = make_engine(settings.database_url)
        try:
            async with make_sessionmaker(engine)() as db:
                result = await tp.publish(settings, db, force=args.force)
        finally:
            await engine.dispose()
    except Exception as exc:  # noqa: BLE001 - one line for the operator
        print(f"tables {args.command} failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result.__dict__, indent=2))
    return 0


# --- parser -----------------------------------------------------------------


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fencepost-control")
    sub = parser.add_subparsers(dest="group", required=True)

    emails = sub.add_parser("emails", help="email templates").add_subparsers(
        dest="command", required=True
    )
    emails.add_parser("list", help="list the previewable emails")
    prev = emails.add_parser("preview", help="render sample emails to HTML + text files")
    prev.add_argument("name", help="a name from `emails list`, or `all`")
    prev.add_argument("--out", default="email-previews", help="output directory")
    prev.add_argument(
        "--locale", choices=[*LOCALES, "all"], default="all", help="language (default: all)"
    )
    prev.add_argument(
        "--env",
        action="store_true",
        help="use the FENCEPOST_* environment (company details, URLs) instead of defaults",
    )

    test = emails.add_parser("send-test", help="send one real email via the configured emailer")
    test.add_argument("to", help="recipient address")
    test.add_argument(
        "--notifications",
        action="store_true",
        help="use the notification sender (FENCEPOST_ALERT_FROM) instead of FENCEPOST_EMAIL_FROM",
    )

    tables = sub.add_parser("tables", help="table publisher (bot tables + policies to every PoP)")
    tops = tables.add_subparsers(dest="command", required=True)
    tops.add_parser("keygen", help="print a new Ed25519 signing key pair")
    pub = tops.add_parser("publish", help="publish the current bundle and notify the PoPs")
    pub.add_argument("--force", action="store_true", help="publish even when nothing changed")
    tops.add_parser("status", help="show the published manifest")

    admin = sub.add_parser("admin", help="data operations (purge, delete, export)")
    ops = admin.add_subparsers(dest="command", required=True)
    s = ops.add_parser("purge-site", help="purge a site's analytics and delete the site")
    s.add_argument("site_id")
    s.add_argument("--analytics-only", action="store_true", help="keep the site itself")
    s.add_argument("--yes", action="store_true")
    o = ops.add_parser("delete-org", help="delete an org, its sites, keys, members, billing")
    o.add_argument("org_id")
    o.add_argument("--yes", action="store_true")
    u = ops.add_parser("delete-user", help="delete a user account")
    u.add_argument("email")
    u.add_argument("--delete-owned-orgs", action="store_true")
    u.add_argument("--yes", action="store_true")
    e = ops.add_parser("export-org", help="export an org's data (JSON or ZIP)")
    e.add_argument("org_id")
    e.add_argument("-o", "--output", required=True, help="file path; .zip writes a ZIP")
    e.add_argument("--analytics", action="store_true", help="include daily ClickHouse counts")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.group == "admin":
        return asyncio.run(_admin(args))
    if args.group == "tables":
        return asyncio.run(_tables(args))
    return _emails(args)


if __name__ == "__main__":
    raise SystemExit(main())
