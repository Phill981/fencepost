"""Data-subject requests: find and delete analytics rows by IP prefix.

The analytics store never holds an address, only its network: ``events.ip_prefix``
is the /24 (IPv4) or /48 (IPv6) the SDK request came from (decide's
``events.IPPrefix``). A data subject can therefore only be matched by that
network, and :func:`normalize_prefix` turns whatever the person typed (an
address, or one of those two networks) into exactly the stored spelling.

Per site, in the site's OWN data region only (services/regions.py):

* ``events`` rows with that prefix;
* ``crawl_ledger`` and ``features`` rows of the same requests. Neither table
  stores the prefix, so they are matched by ``request_id`` against the
  matching events (collected first, in chunks). Ledger rows older than the
  events' 30-day TTL can no longer be tied to any network and stay;
* ``events_hourly`` holds per-hour counts without any network and is not
  touched (it is not personal data).

Deletion uses ClickHouse lightweight ``DELETE FROM`` (synchronous by default
since 24.4: the rows are gone from every query when the call returns; disk
space is reclaimed by later merges). Ledger and features go first, the events
last, so a retry after a failure still finds the request ids. A table missing
on an older store is reported as ``absent``; a region without a configured
store is reported as ``not_configured`` and nothing is claimed about it.
"""

import ipaddress
import logging
import secrets
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.db import utcnow
from fencepost_control.models import Org, Site
from fencepost_control.services.clickhouse import ClickHouse, ClickHouseError
from fencepost_control.services.dataops import DataOpsError, _is_missing_table
from fencepost_control.services.regions import site_region

log = logging.getLogger("fencepost.dsr")

#: Tables matched through the request ids of the matching events.
LINKED_TABLES = ("crawl_ledger", "features")
#: Request ids per ``IN`` list (they travel as a URL parameter).
CHUNK = 1000
RECEIPT_FORMAT = "fencepost-ip-prefix-deletion/1"


class PrefixError(ValueError):
    """The text is neither an address nor a stored network (errors.py codes)."""


def normalize_prefix(text: str) -> str:
    """``203.0.113.7`` → ``203.0.113.0/24``; ``2001:db8:1:2::5`` → ``2001:db8:1::/48``."""
    raw = (text or "").strip()
    if not raw:
        raise PrefixError("Enter an IP address or network.")
    try:
        if "/" in raw:
            net = ipaddress.ip_network(raw, strict=False)
            v4 = net.version == 4
            if net.prefixlen != (24 if v4 else 48):
                raise PrefixError(
                    "Only /24 (IPv4) and /48 (IPv6) networks are stored. Enter an address "
                    "or one of those."
                )
            addr = net.network_address
        else:
            addr = ipaddress.ip_address(raw)
    except ValueError as exc:
        if isinstance(exc, PrefixError):
            raise
        raise PrefixError("Enter an IP address or network.") from exc
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    length = 24 if addr.version == 4 else 48
    return ipaddress.ip_network(f"{addr}/{length}", strict=False).compressed


async def scope_sites(db: AsyncSession, org: Org, site_id: str | None) -> list[Site]:
    """One site of the org, or all of them; a foreign site id is refused."""
    query = select(Site).where(Site.org_id == org.id).order_by(Site.created_at, Site.id)
    if site_id:
        query = query.where(Site.id == site_id)
    sites = list((await db.scalars(query)).all())
    if site_id and not sites:
        raise DataOpsError("Site not found", 404)
    return sites


def _ids_param(ids: list[str]) -> str:
    quoted = ("'" + i.replace("\\", "\\\\").replace("'", "\\'") + "'" for i in ids)
    return "[" + ",".join(quoted) + "]"


async def _table_count(ch: ClickHouse, table: str, site: Site, ids: list[str]) -> int | None:
    total = 0
    for i in range(0, len(ids), CHUNK):
        try:
            rows = await ch.rows(
                f"SELECT count() AS n FROM {table} WHERE site_id = {{site:String}} "
                "AND request_id IN {ids:Array(String)} FORMAT JSON",
                {"site": site.id, "ids": _ids_param(ids[i : i + CHUNK])},
            )
        except ClickHouseError as exc:
            if _is_missing_table(exc):
                return None
            raise
        total += int(rows[0]["n"]) if rows else 0
    return total


async def _request_ids(ch: ClickHouse, site: Site, prefix: str) -> list[str]:
    rows = await ch.rows(
        "SELECT request_id FROM events WHERE site_id = {site:String} "
        "AND ip_prefix = {prefix:String} GROUP BY request_id FORMAT JSON",
        {"site": site.id, "prefix": prefix},
    )
    return [r["request_id"] for r in rows]


def _store_error(region: str, exc: ClickHouseError) -> DataOpsError:
    # The store's own error text stays in the log; the owner gets the region only.
    log.warning("ClickHouse (%s) refused a data-subject request: %s", region, exc)
    return DataOpsError(
        f"The analytics store ({region}) refused the request. Try again later.", 502
    )


async def _site_counts(ch: ClickHouse, site: Site, prefix: str) -> dict[str, Any]:
    rows = await ch.rows(
        "SELECT count() AS n, min(ts) AS first_seen, max(ts) AS last_seen FROM events "
        "WHERE site_id = {site:String} AND ip_prefix = {prefix:String} FORMAT JSON",
        {"site": site.id, "prefix": prefix},
    )
    n = int(rows[0]["n"]) if rows else 0
    out: dict[str, Any] = {
        "events": n,
        "first_seen": rows[0]["first_seen"] if n else None,
        "last_seen": rows[0]["last_seen"] if n else None,
    }
    ids = await _request_ids(ch, site, prefix) if n else []
    for table in LINKED_TABLES:
        count = await _table_count(ch, table, site, ids) if ids else 0
        out[table] = "absent" if count is None else count
    return out


def _site_head(site: Site) -> dict[str, Any]:
    return {"site_id": site.id, "name": site.name, "region": site_region(site)}


async def search(clients: dict[str, ClickHouse], sites: list[Site], prefix: str) -> dict:
    """Dry run: what a deletion of ``prefix`` would remove, per site."""
    out = []
    for site in sites:
        head = _site_head(site)
        ch = clients.get(head["region"])
        if ch is None:
            out.append({**head, "store": "not_configured"})
            continue
        try:
            out.append({**head, "store": "configured", **await _site_counts(ch, site, prefix)})
        except ClickHouseError as exc:
            raise _store_error(head["region"], exc) from exc
    return {"prefix": prefix, "sites": out, **_totals(out)}


def _totals(sites: list[dict]) -> dict[str, Any]:
    configured = [s for s in sites if s["store"] == "configured"]
    totals = {t: 0 for t in ("events", *LINKED_TABLES)}
    for s in configured:
        for t in totals:
            if isinstance(s.get(t), int):
                totals[t] += s[t]
    return {
        "totals": totals,
        "stores_configured": len(configured) == len(sites) and bool(sites),
        "unsearched_sites": [s["site_id"] for s in sites if s["store"] != "configured"],
    }


async def _delete_where(ch: ClickHouse, table: str, where: str, params: dict) -> bool:
    """False when the table does not exist on this store."""
    try:
        await ch.execute(f"DELETE FROM {table} WHERE {where}", params)
    except ClickHouseError as exc:
        if _is_missing_table(exc):
            return False
        raise
    return True


async def _delete_site(ch: ClickHouse, site: Site, prefix: str) -> dict[str, Any]:
    counts = await _site_counts(ch, site, prefix)
    ids = await _request_ids(ch, site, prefix) if counts["events"] else []
    for table in LINKED_TABLES:
        if counts[table] == "absent" or not ids:
            continue
        for i in range(0, len(ids), CHUNK):
            await _delete_where(
                ch,
                table,
                "site_id = {site:String} AND request_id IN {ids:Array(String)}",
                {"site": site.id, "ids": _ids_param(ids[i : i + CHUNK])},
            )
    if counts["events"]:
        await _delete_where(
            ch,
            "events",
            "site_id = {site:String} AND ip_prefix = {prefix:String}",
            {"site": site.id, "prefix": prefix},
        )
    return counts


async def delete(
    clients: dict[str, ClickHouse], org: Org, sites: list[Site], prefix: str, actor: str,
    site_scope: str | None,
) -> dict[str, Any]:
    """Delete the rows and return the receipt (also the audit entry's diff)."""
    out = []
    for site in sites:
        head = _site_head(site)
        ch = clients.get(head["region"])
        if ch is None:
            out.append({**head, "store": "not_configured"})
            continue
        try:
            out.append({**head, "store": "configured", **await _delete_site(ch, site, prefix)})
        except ClickHouseError as exc:
            raise _store_error(head["region"], exc) from exc
    receipt = {
        "format": RECEIPT_FORMAT,
        "receipt_id": "dsr_" + secrets.token_hex(8),
        "org_id": org.id,
        "org_name": org.name,
        "scope": "site" if site_scope else "org",
        "prefix": prefix,
        "requested_by": actor,
        "deleted_at": utcnow().isoformat() + "Z",
        "sites": out,
        **_totals(out),
        "not_covered": [
            "events_hourly: hourly counts per site, family and verdict hold no network",
            "crawl_ledger rows older than the 30-day event retention cannot be tied to a network",
            "backups follow their own retention",
        ],
    }
    log.warning("ip-prefix deletion %s in %s by %s: %s", prefix, org.id, actor, receipt["totals"])
    return receipt
