"""Fire a spike alert at one webhook destination through the durable queue.

Runs the control plane's own delivery path (services/alerts.py deliver_notice)
against the e2e database: the alert is queued in ``webhook_outbox`` and the
running control plane's worker sends it. Prints the queued event id.
Test tooling only, never shipped.

    uv run --project apps/control python tests/e2e/support/fire_webhook_alert.py DB SECRET DEST
"""

import asyncio
import sys

from sqlalchemy import select

from fencepost_control.config import Settings
from fencepost_control.db import make_engine, make_sessionmaker, utcnow
from fencepost_control.models import AlertDestination, Site, WebhookOutbox
from fencepost_control.services.alert_config import as_inline, with_locales
from fencepost_control.services.alerts import AlertNotice, RecordingNotifier, deliver_notice
from fencepost_control.services.emailer import ConsoleEmailer


async def main(db_path: str, secret: str, dest_id: str) -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite+aiosqlite:///{db_path}",
        secret_key=secret,
        webhook_allow_private=True,
    )
    engine = make_engine(settings.database_url)
    try:
        async with make_sessionmaker(engine)() as s:
            dest = await s.get(AlertDestination, dest_id)
            site = await s.get(Site, dest.site_id)
            entry = (await with_locales(s, site.id, [as_inline(dest)]))[0]
            notice = AlertNotice(
                kind="spike",
                site_id=site.id,
                site_name=site.name,
                message=f"Traffic spike on {site.id}: 900 decisions in the last hour vs "
                "trailing avg 100",
                payload={"decisions": 900, "trailing_avg": 100.0},
                fired_at=utcnow(),
            )
            sent = await deliver_notice(
                entry, notice, emailer=ConsoleEmailer(), notifier=RecordingNotifier(settings),
                settings=settings, db=s,
            )
            if not sent:
                raise SystemExit(f"destination {dest_id} is not a usable webhook")
            await s.commit()
            row = await s.scalar(
                select(WebhookOutbox)
                .where(WebhookOutbox.destination_id == dest_id)
                .order_by(WebhookOutbox.created_at.desc())
                .limit(1)
            )
            print(row.event_id)
    finally:
        await engine.dispose()


asyncio.run(main(*sys.argv[1:4]))
