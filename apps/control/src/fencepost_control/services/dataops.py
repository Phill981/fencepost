"""DPA data tooling: purge a site, delete an org or a user, export an org.

Used by the owner-only API (api/admin.py) and the operator CLI (cli.py).

Postgres deletion walks the foreign keys of ``Base.metadata``: deleting a row
first deletes every row that references it, recursively. Tables added later
are therefore covered without touching this module, as long as they declare
their foreign key (every model does).

ClickHouse deletion runs in the site's OWN data region only
(services/regions.py): ``ALTER TABLE <t> DELETE WHERE site_id = …`` for
events, the hourly rollup, the pay-per-crawl ledger and the ML features. These
are ClickHouse mutations: accepted at once, applied in the background
(normally seconds to minutes; ``system.mutations`` shows progress). A table
that does not exist on a store (older schema) is reported as ``absent``. Any
other ClickHouse error aborts the operation BEFORE Postgres is touched, so the
site still exists and the purge can simply be retried.

What is not deleted: users stay when an org is deleted (they may belong to
other orgs; a user deletes their own account), short-lived Redis counters
expire on their own (minutes to 6 h), and backups follow their own retention.
"""

import io
import json
import logging
import secrets
import zipfile
from collections import defaultdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import Table, delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.db import Base, utcnow
from fencepost_control.models import (
    AuditLog,
    EmailSuppression,
    LegalConsent,
    MagicLinkRedemption,
    Membership,
    Org,
    Site,
    User,
)
from fencepost_control.services.clickhouse import ClickHouse, ClickHouseError, weighted
from fencepost_control.services.regions import site_region
from fencepost_control.services.security import audit, confirm_serializer

log = logging.getLogger("fencepost.dataops")

#: ClickHouse tables holding per-site rows (infra/clickhouse/*.sql).
ANALYTICS_TABLES = ("events", "events_hourly", "crawl_ledger", "features")
#: Columns never exported (hashes of secrets, encrypted TOTP seeds).
SECRET_COLUMNS = frozenset({"hash", "token_hash", "code_hash", "totp_secret"})
CONFIRM_MAX_AGE_S = 10 * 60


class DataOpsError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


# --- confirmation tokens ----------------------------------------------------


def issue_confirmation(secret_key: str, action: str, target: str, actor: str) -> str:
    return confirm_serializer(secret_key).dumps(
        {"a": action, "t": target, "u": actor, "n": secrets.token_urlsafe(16)}
    )


async def consume_confirmation(
    db: AsyncSession, secret_key: str, token: str, action: str, target: str, actor: str
) -> bool:
    """True once per token: valid, for this action/target/actor, and not used before."""
    try:
        data = confirm_serializer(secret_key).loads(token, max_age=CONFIRM_MAX_AGE_S)
    except Exception:
        return False
    nonce = data.get("n") if isinstance(data, dict) else None
    if not isinstance(nonce, str) or {k: v for k, v in data.items() if k != "n"} != {
        "a": action, "t": target, "u": actor
    }:
        return False
    # The sign-in links' nonce table: rows older than the token's lifetime are
    # pruned there, and a primary-key clash means "used".
    key = f"confirm:{nonce}"
    if await db.get(MagicLinkRedemption, key) is not None:
        return False
    db.add(MagicLinkRedemption(nonce=key, email=actor, used_at=utcnow()))
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        return False
    await db.commit()
    return True


async def release_confirmation(db: AsyncSession, secret_key: str, token: str | None) -> None:
    """The action was refused after the token was used: it may be used again."""
    try:
        data = confirm_serializer(secret_key).loads(token or "")
    except Exception:
        return
    nonce = data.get("n") if isinstance(data, dict) else None
    if isinstance(nonce, str):
        await db.rollback()
        await db.execute(
            delete(MagicLinkRedemption).where(MagicLinkRedemption.nonce == f"confirm:{nonce}")
        )
        await db.commit()


# --- Postgres: foreign-key walk ----------------------------------------------


def _children(table: Table) -> list[tuple[Table, str, str]]:
    """(child table, its FK column, the referenced column) for every FK to ``table``."""
    out = []
    for child in Base.metadata.sorted_tables:
        for fk in child.foreign_keys:
            if fk.column.table is table:
                out.append((child, fk.parent.name, fk.column.name))
    return out


async def _walk(db: AsyncSession, table: Table, where, counts: dict, dry: bool, path=()):
    if table.name in path:  # a cycle: nothing in this schema has one
        return
    for child, fk_col, ref_col in _children(table):
        parent_keys = select(table.c[ref_col]).where(where)
        await _walk(db, child, child.c[fk_col].in_(parent_keys), counts, dry, (*path, table.name))
    if dry:
        n = await db.scalar(select(func.count()).select_from(table).where(where))
    else:
        n = (await db.execute(delete(table).where(where))).rowcount
    if n:
        counts[table.name] += n


async def cascade(db: AsyncSession, table: Table, where, dry: bool = False) -> dict[str, int]:
    """Delete (or with ``dry`` count) the rows matching ``where`` and all rows referencing them."""
    counts: dict[str, int] = defaultdict(int)
    await _walk(db, table, where, counts, dry)
    return dict(counts)


def _t(model) -> Table:
    return model.__table__


# --- ClickHouse -------------------------------------------------------------


def _is_missing_table(exc: ClickHouseError) -> bool:
    body = exc.body or str(exc)
    return "UNKNOWN_TABLE" in body or "Code: 60." in body


async def purge_site_analytics(clients: dict[str, ClickHouse], site: Site) -> dict[str, Any]:
    """Schedule deletion of the site's rows in its own region's store."""
    region = site_region(site)
    ch = clients.get(region)
    if ch is None:
        return {"region": region, "store": "not_configured", "tables": {}}
    tables: dict[str, str] = {}
    for table in ANALYTICS_TABLES:
        try:
            await ch.execute(
                f"ALTER TABLE {table} DELETE WHERE site_id = {{site:String}}", {"site": site.id}
            )
            tables[table] = "scheduled"
        except ClickHouseError as exc:
            if not _is_missing_table(exc):
                log.warning("ClickHouse (%s) refused the purge of %s: %s", region, table, exc)
                raise DataOpsError(
                    f"The analytics store ({region}) refused the purge of {table}. "
                    "Try again later.",
                    502,
                ) from exc
            tables[table] = "absent"
    return {"region": region, "store": "configured", "tables": tables}


# --- operations -------------------------------------------------------------


async def site_summary(db: AsyncSession, site: Site) -> dict[str, int]:
    return await cascade(db, _t(Site), _t(Site).c.id == site.id, dry=True)


async def purge_site(
    db: AsyncSession,
    clients: dict[str, ClickHouse],
    site: Site,
    actor: str,
    analytics_only: bool = False,
) -> dict[str, Any]:
    """Purge a site's analytics; unless ``analytics_only``, delete the site too."""
    analytics = await purge_site_analytics(clients, site)
    receipt: dict[str, Any] = {
        "site_id": site.id,
        "analytics": analytics,
        "postgres": {},
        "at": utcnow().isoformat(),
    }
    org_id = site.org_id
    if not analytics_only:
        db.expunge(site)
        receipt["postgres"] = await cascade(db, _t(Site), _t(Site).c.id == site.id)
    action = "site.analytics_purged" if analytics_only else "site.purged"
    audit(db, org_id, actor, action, site.id, receipt)
    await db.commit()
    log.info("%s %s by %s: %s", action, site.id, actor, receipt)
    return receipt


async def org_summary(db: AsyncSession, org: Org) -> dict[str, int]:
    return await cascade(db, _t(Org), _t(Org).c.id == org.id, dry=True)


async def delete_org(
    db: AsyncSession, clients: dict[str, ClickHouse], stripe, org: Org, actor: str
) -> dict[str, Any]:
    """Purge every site's analytics, cancel billing, delete the org and its rows.

    Each step can fail without leaving the org half-deleted in Postgres: a
    retry repeats the (idempotent) purges and continues. The org's audit log
    goes with it, so the receipt (returned and logged on ``fencepost.dataops``)
    is the record of the deletion.
    """
    sites = (await db.scalars(select(Site).where(Site.org_id == org.id))).all()
    analytics = {s.id: await purge_site_analytics(clients, s) for s in sites}
    if org.stripe_subscription_id:
        try:
            await stripe.cancel_subscription(org.stripe_subscription_id)
        except Exception as exc:
            raise DataOpsError(f"Stripe refused to cancel the subscription: {exc}", 502) from exc
    org_id = org.id
    receipt = {
        "org_id": org_id,
        "actor": actor,
        "stripe_subscription_cancelled": org.stripe_subscription_id,
        "stripe_customer": org.stripe_customer_id,
        "analytics": analytics,
        "at": utcnow().isoformat(),
    }
    db.expunge_all()
    receipt["postgres"] = await cascade(db, _t(Org), _t(Org).c.id == org_id)
    await db.commit()
    log.warning("org.deleted %s: %s", org_id, receipt)
    return receipt


async def sole_owner_orgs(db: AsyncSession, user: User) -> list[Org]:
    """Orgs where ``user`` is the only owner."""
    owned = (
        await db.scalars(
            select(Org)
            .join(Membership, Membership.org_id == Org.id)
            .where(Membership.user_id == user.id, Membership.role == "owner")
        )
    ).all()
    out = []
    for org in owned:
        owners = await db.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.org_id == org.id, Membership.role == "owner")
        )
        if owners == 1:
            out.append(org)
    return out


async def delete_user(
    db: AsyncSession,
    clients: dict[str, ClickHouse],
    stripe,
    user: User,
    actor: str,
    delete_owned_orgs: bool = False,
) -> dict[str, Any]:
    """Delete a user account; their email is pseudonymised in remaining audit logs.

    Orgs the user is the only owner of must go too (``delete_owned_orgs``);
    otherwise the call is refused, listing them, so nobody is left with an
    ownerless org by accident.
    """
    owned = await sole_owner_orgs(db, user)
    if owned and not delete_owned_orgs:
        names = ", ".join(f"{o.name} ({o.id})" for o in owned)
        raise DataOpsError(
            f"The user is the only owner of: {names}. Transfer ownership or delete those orgs "
            "too (delete_owned_orgs)."
        )
    user_id, email = user.id, user.email
    deleted_orgs = []
    for org in owned:
        deleted_orgs.append(await delete_org(db, clients, stripe, org, actor))
    remaining = (
        await db.scalars(select(Membership.org_id).where(Membership.user_id == user_id))
    ).all()
    alias = f"deleted-user:{user_id}"
    await db.execute(update(AuditLog).where(AuditLog.actor == email).values(actor=alias))
    await db.execute(update(AuditLog).where(AuditLog.target == email).values(target=alias))
    await db.execute(delete(MagicLinkRedemption).where(MagicLinkRedemption.email == email))
    await db.execute(delete(EmailSuppression).where(EmailSuppression.email == email))
    db.expunge_all()
    counts = await cascade(db, _t(User), _t(User).c.id == user_id)
    for org_id in remaining:
        audit(db, org_id, actor if actor != email else alias, "user.deleted", alias)
    await db.commit()
    receipt = {
        "user_id": user_id,
        "postgres": counts,
        "deleted_orgs": [o["org_id"] for o in deleted_orgs],
        "at": utcnow().isoformat(),
    }
    log.warning("user.deleted %s: %s", user_id, receipt)
    return receipt


# --- export -----------------------------------------------------------------


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


async def _collect(db: AsyncSession, table: Table, where, out: dict, path=()) -> None:
    if table.name in path:
        return
    rows = (await db.execute(select(table).where(where))).mappings().all()
    if rows:
        out.setdefault(table.name, []).extend(
            {k: _jsonable(v) for k, v in r.items() if k not in SECRET_COLUMNS} for r in rows
        )
    for child, fk_col, ref_col in _children(table):
        keys = select(table.c[ref_col]).where(where)
        await _collect(db, child, child.c[fk_col].in_(keys), out, (*path, table.name))


async def export_org(
    db: AsyncSession, clients: dict[str, ClickHouse], org: Org, include_analytics: bool = False
) -> dict[str, Any]:
    """Every Postgres row belonging to the org (secrets hashed at rest are left out),
    the members' accounts, and optionally daily per-family/verdict counts per site."""
    tables: dict[str, list] = {}
    await _collect(db, _t(Org), _t(Org).c.id == org.id, tables)
    members = (
        await db.scalars(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(Membership.org_id == org.id)
        )
    ).all()
    consents: dict[str, list] = {}
    for c in (
        await db.scalars(
            select(LegalConsent)
            .where(LegalConsent.user_id.in_([u.id for u in members]))
            .order_by(LegalConsent.accepted_at)
        )
    ).all():
        consents.setdefault(c.user_id, []).append(
            {
                "document": c.document,
                "version": c.version,
                "accepted_at": _jsonable(c.accepted_at),
                "ip_prefix": c.ip_prefix,
                "source": c.source,
            }
        )
    tables["users"] = [
        {
            "id": u.id,
            "email": u.email,
            "name": u.name,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "job_role": u.job_role,
            "heard_about": u.heard_about,
            "email_verified_at": _jsonable(u.email_verified_at),
            "marketing_opt_in": bool(u.marketing_opt_in),
            "marketing_opt_in_at": _jsonable(u.marketing_opt_in_at),
            "created_at": _jsonable(u.created_at),
            "mfa_enabled": u.totp_enabled_at is not None,
            "legal_consents": consents.get(u.id, []),
        }
        for u in members
    ]
    out: dict[str, Any] = {
        "format": "fencepost-org-export/1",
        "exported_at": utcnow().isoformat(),
        "org_id": org.id,
        "tables": tables,
    }
    if include_analytics:
        out["analytics"] = await _analytics(db, clients, org)
    return out


async def _analytics(db: AsyncSession, clients: dict[str, ClickHouse], org: Org) -> dict:
    sites = (await db.scalars(select(Site).where(Site.org_id == org.id))).all()
    result: dict[str, Any] = {}
    for site in sites:
        ch = clients.get(site_region(site))
        if ch is None:
            result[site.id] = {"region": site_region(site), "store": "not_configured"}
            continue
        rows = await ch.rows(
            "SELECT toString(toDate(ts)) AS day, family, verdict, "
            f"{weighted()} AS requests FROM events WHERE site_id = {{site:String}} "
            "GROUP BY day, family, verdict ORDER BY day, family, verdict FORMAT JSON",
            {"site": site.id},
        )
        result[site.id] = {"region": site_region(site), "daily": rows}
    return result


def export_zip(export: dict[str, Any]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        manifest = {k: v for k, v in export.items() if k not in ("tables", "analytics")}
        manifest["files"] = [f"{name}.json" for name in export["tables"]]
        for name, rows in export["tables"].items():
            zf.writestr(f"{name}.json", json.dumps(rows, indent=2, default=str))
        if "analytics" in export:
            zf.writestr("analytics.json", json.dumps(export["analytics"], indent=2, default=str))
            manifest["files"].append("analytics.json")
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))
    return buf.getvalue()
