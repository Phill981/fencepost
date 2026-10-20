"""The admin panel's numbers, computed live from Postgres (and ClickHouse) on every call.

No copies, no caches: every function reads the product tables as they are.
Rows are bucketed in Python (portable between SQLite and Postgres; fine at
the MVP's size). Anything this deployment cannot measure is returned as
``{"available": false, "reason": ...}`` — never as a made-up zero.

Columns that the registration work adds (``orgs.country``, ``company_size``,
``primary_goals``, ``job_role``, ``users.heard_about``) are read with
``getattr`` and reported as unavailable until they exist.
"""

import statistics
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from fencepost_control.models import (
    ApiKey,
    AuditLog,
    FakeStripeObject,
    LegalBroadcastRecipient,
    Membership,
    Org,
    Site,
    UsageHourly,
    User,
    UserSession,
)
from fencepost_control.services.clickhouse import WEIGHT, ClickHouse, ClickHouseError, weighted
from fencepost_control.services.crawl_statements import (
    BILLABLE,
    commission_micros,
    month_window,
    recent_months,
)
from fencepost_control.services.plans import (
    PAID_PLANS,
    PAY_PER_CRAWL_COMMISSION_PCT,
    normalize_plan,
    overage_cost_cents,
    plan_spec,
)

#: Subscription states that bring in money each month.
PAYING = ("active", "past_due")
NEAR_LIMIT_PCT = 80


def _day(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def _week_start(dt: datetime) -> datetime:
    d = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return d - timedelta(days=d.weekday())


def _days(now: datetime, n: int) -> list[str]:
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=n - 1)
    return [_day(start + timedelta(days=i)) for i in range(n)]


def _weeks(now: datetime, n: int) -> list[str]:
    start = _week_start(now) - timedelta(weeks=n - 1)
    return [_day(start + timedelta(weeks=i)) for i in range(n)]


def _median_hours(deltas: list[timedelta]) -> float | None:
    hours = [d.total_seconds() / 3600 for d in deltas if d.total_seconds() >= 0]
    return round(statistics.median(hours), 1) if hours else None


def _unavailable(reason: str) -> dict[str, Any]:
    return {"available": False, "reason": reason}


def _breakdown(values: list[Any]) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    unknown = 0
    for v in values:
        items = v if isinstance(v, list) else [v]
        if not items or all(i in (None, "") for i in items):
            unknown += 1
            continue
        for i in items:
            if i not in (None, ""):
                counts[str(i)] += 1
    rows = [{"key": k, "count": n} for k, n in counts.most_common()]
    return {"available": True, "rows": rows, "unknown": unknown}


async def _column_values(db: AsyncSession, model, name: str) -> dict[str, Any]:
    col = getattr(model, name, None)
    if col is None:
        return _unavailable("not collected yet (needs the registration columns)")
    return _breakdown(list((await db.scalars(select(col))).all()))


# --- users & orgs ---------------------------------------------------------------


async def overview(db: AsyncSession, now: datetime) -> dict[str, Any]:
    users = (await db.execute(select(User.created_at, User.suspended_at))).all()
    orgs = (await db.execute(select(Org.created_at, Org.plan, Org.suspended_at))).all()
    daily = {d: {"date": d, "users": 0, "orgs": 0} for d in _days(now, 30)}
    weekly = {w: {"week": w, "users": 0, "orgs": 0} for w in _weeks(now, 12)}
    for created, _ in users:
        if _day(created) in daily:
            daily[_day(created)]["users"] += 1
        if _day(_week_start(created)) in weekly:
            weekly[_day(_week_start(created))]["users"] += 1
    for created, _, _ in orgs:
        if _day(created) in daily:
            daily[_day(created)]["orgs"] += 1
        if _day(_week_start(created)) in weekly:
            weekly[_day(_week_start(created))]["orgs"] += 1

    async def active(days: int) -> int:
        return int(
            await db.scalar(
                select(func.count(func.distinct(UserSession.user_id))).where(
                    UserSession.last_seen_at >= now - timedelta(days=days)
                )
            )
            or 0
        )

    role_col = getattr(Membership, "job_role", None)
    roles = (
        await _column_values(db, Membership, "job_role")
        if role_col is not None
        else await _column_values(db, User, "job_role")
    )
    return {
        "users": len(users),
        "orgs": len(orgs),
        "users_suspended": sum(1 for _, s in users if s is not None),
        "orgs_suspended": sum(1 for *_, s in orgs if s is not None),
        "new_users_7d": sum(1 for c, _ in users if c >= now - timedelta(days=7)),
        "new_users_30d": sum(1 for c, _ in users if c >= now - timedelta(days=30)),
        "active_7d": await active(7),
        "active_30d": await active(30),
        "daily": list(daily.values()),
        "weekly": list(weekly.values()),
        "by_plan": _breakdown([normalize_plan(p) for _, p, _ in orgs]),
        "by_country": await _column_values(db, Org, "country"),
        "by_company_size": await _column_values(db, Org, "company_size"),
        "by_goal": await _column_values(db, Org, "primary_goals"),
        "by_role": roles,
        "by_heard_about": await _column_values(db, User, "heard_about"),
    }


# --- activation funnel ------------------------------------------------------------

FUNNEL_STEPS = ("signed_up", "company", "first_site", "first_key", "first_event", "paid")


async def funnel(db: AsyncSession, now: datetime, weeks: int = 12) -> dict[str, Any]:
    """Per user: signed up → company step → first site → first key → first event → paid.

    A step counts when the user's org (any org they belong to) reached it.
    Times: ``first_event`` only has ``api_keys.last_seen_at`` (the LATEST
    check-in), so no time is computed into or out of it; ``company`` has no
    timestamp of its own either.
    """
    company_col = getattr(Org, "company_size", None) or getattr(Org, "country", None)
    users = (await db.execute(select(User.id, User.created_at))).all()
    member = defaultdict(list)
    for uid, oid in (await db.execute(select(Membership.user_id, Membership.org_id))).all():
        member[uid].append(oid)
    company_done: set[str] = set()
    if company_col is not None:
        company_done = set((await db.scalars(select(Org.id).where(company_col.is_not(None)))).all())
    first_site: dict[str, datetime] = {}
    for oid, created in (await db.execute(select(Site.org_id, Site.created_at))).all():
        first_site[oid] = min(created, first_site.get(oid, created))
    first_key: dict[str, datetime] = {}
    seen: set[str] = set()
    for oid, created, last_seen in (
        await db.execute(
            select(Site.org_id, ApiKey.created_at, ApiKey.last_seen_at).join(
                Site, Site.id == ApiKey.site_id
            )
        )
    ).all():
        first_key[oid] = min(created, first_key.get(oid, created))
        if last_seen is not None:
            seen.add(oid)
    paid_at: dict[str, datetime] = {}
    for oid, at in (
        await db.execute(
            select(AuditLog.org_id, AuditLog.at).where(AuditLog.action == "billing.plan_activated")
        )
    ).all():
        paid_at[oid] = min(at, paid_at.get(oid, at))
    paying = set(
        (await db.scalars(select(Org.id).where(Org.stripe_subscription_id.is_not(None)))).all()
    )

    def reached(uid: str, created: datetime) -> dict[str, Any]:
        orgs = member.get(uid, [])

        def earliest(table: dict[str, datetime]) -> datetime | None:
            found = [table[o] for o in orgs if o in table]
            return min(found) if found else None

        site = earliest(first_site)
        key = earliest(first_key)
        paid_time = earliest(paid_at)
        return {
            "signed_up": created,
            "company": True if any(o in company_done for o in orgs) else None,
            "first_site": site,
            "first_key": key,
            "first_event": True if any(o in seen for o in orgs) else None,
            "paid": paid_time or (True if any(o in paying for o in orgs) else None),
        }

    cohort_keys = _weeks(now, weeks)
    cohorts: dict[str, list[dict[str, Any]]] = {k: [] for k in cohort_keys}
    everyone = []
    for uid, created in users:
        r = reached(uid, created)
        everyone.append(r)
        week = _day(_week_start(created))
        if week in cohorts:
            cohorts[week].append(r)

    def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
        steps = []
        prev = None
        for step in FUNNEL_STEPS:
            if step == "company" and company_col is None:
                steps.append({"step": step, "available": False, "count": None})
                continue
            n = sum(1 for r in rows if r[step] is not None)
            base = prev if prev is not None else n
            steps.append(
                {
                    "step": step,
                    "available": True,
                    "count": n,
                    "conversion_pct": round(100 * n / base, 1) if base else None,
                    "of_signups_pct": round(100 * n / len(rows), 1) if rows else None,
                }
            )
            prev = n
        timed = [("signed_up", "first_site"), ("first_site", "first_key"), ("signed_up", "paid")]
        medians = {}
        for a, b in timed:
            deltas = [
                r[b] - r[a]
                for r in rows
                if isinstance(r[a], datetime) and isinstance(r[b], datetime)
            ]
            medians[f"{a}__{b}"] = _median_hours(deltas)
        return {"users": len(rows), "steps": steps, "median_hours": medians}

    return {
        "steps": list(FUNNEL_STEPS),
        "total": summarize(everyone),
        "cohorts": [{"week": k, **summarize(cohorts[k])} for k in cohort_keys],
        "notes": {
            "company": None if company_col is not None else "needs the registration columns",
            "first_event": "from api_keys.last_seen_at: reached or not, no time",
        },
    }


# --- revenue ----------------------------------------------------------------------------


def _invoice_bucket(inv: dict[str, Any]) -> str:
    status = inv.get("status")
    if status == "open" and int(inv.get("attempt_count") or 0) > 0:
        return "failed"
    return status if status in ("paid", "open", "void", "uncollectible", "draft") else "other"


async def revenue(
    db: AsyncSession,
    now: datetime,
    test_mode: bool,
    clickhouses: dict[str, ClickHouse] | None = None,
) -> dict[str, Any]:
    orgs = list((await db.scalars(select(Org))).all())
    by_plan = {
        p: {"plan": p, "subscriptions": 0, "mrr_cents": 0, "price_from": plan_spec(p).price_from}
        for p in PAID_PLANS
    }
    statuses: Counter[str] = Counter()
    for org in orgs:
        if org.subscription_status:
            statuses[org.subscription_status] += 1
        plan = normalize_plan(org.plan)
        if org.stripe_subscription_id and org.subscription_status in PAYING and plan in by_plan:
            by_plan[plan]["subscriptions"] += 1
            by_plan[plan]["mrr_cents"] += plan_spec(plan).price_eur * 100
    mrr = sum(p["mrr_cents"] for p in by_plan.values())

    created = (
        await db.execute(
            select(AuditLog.org_id, AuditLog.diff_json).where(AuditLog.action == "org.created")
        )
    ).all()
    trial_orgs = {oid for oid, diff in created if (diff or {}).get("trial")}
    downgraded = (
        await db.execute(
            select(AuditLog.org_id, AuditLog.diff_json).where(
                AuditLog.action == "billing.downgraded"
            )
        )
    ).all()
    expired = {oid for oid, diff in downgraded if (diff or {}).get("reason") == "trial expired"}
    activated = set(
        (
            await db.scalars(
                select(AuditLog.org_id).where(AuditLog.action == "billing.plan_activated")
            )
        ).all()
    )
    running = [
        o
        for o in orgs
        if o.trial_ends_at and o.trial_ends_at > now and not o.stripe_subscription_id
    ]

    # Overage this month so far, from the metered counter (what the next
    # invoices will carry), per paying org.
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    mtd = dict(
        (
            await db.execute(
                select(Site.org_id, func.coalesce(func.sum(UsageHourly.decisions), 0))
                .join(Site, Site.id == UsageHourly.site_id)
                .where(UsageHourly.hour >= month_start)
                .group_by(Site.org_id)
            )
        ).all()
    )
    projected_overage = sum(
        overage_cost_cents(o.plan, int(mtd.get(o.id, 0)))
        for o in orgs
        if o.stripe_subscription_id and o.subscription_status in PAYING
    )

    invoices: dict[str, Any]
    if test_mode:
        rows = (
            await db.scalars(
                select(FakeStripeObject.data).where(FakeStripeObject.object == "invoice")
            )
        ).all()
        buckets: dict[str, dict[str, int]] = {}
        invoiced_overage = 0
        for inv in rows:
            b = buckets.setdefault(_invoice_bucket(inv), {"count": 0, "amount_cents": 0})
            b["count"] += 1
            b["amount_cents"] += int(inv.get("total") or 0)
            for line in (inv.get("lines") or {}).get("data") or []:
                if str(line.get("description", "")).startswith("Requests over"):
                    invoiced_overage += int(line.get("amount") or 0)
        invoices = {"available": True, "by_status": buckets, "overage_cents": invoiced_overage}
    else:
        invoices = _unavailable(
            "live Stripe: invoices are not mirrored into the database; see the Stripe dashboard"
        )

    return {
        "test_mode": test_mode,
        "currency": "eur",
        "mrr_cents": mrr,
        "arr_cents": mrr * 12,
        "by_plan": list(by_plan.values()),
        "subscriptions": {
            "active": statuses.get("active", 0),
            "past_due": statuses.get("past_due", 0),
            "canceled": statuses.get("canceled", 0),
            "by_status": dict(statuses),
        },
        "cancel_at_period_end": sum(1 for o in orgs if o.cancel_at_period_end),
        "in_grace": sum(1 for o in orgs if o.grace_until is not None),
        "trials": {
            "running": len(running),
            "started": len(trial_orgs),
            "converted": len(trial_orgs & activated),
            "expired": len(trial_orgs & expired),
        },
        "overage": {"projected_month_cents": projected_overage},
        "invoices": invoices,
        "pay_per_crawl": await pay_per_crawl_months(clickhouses or {}, now),
    }


# --- usage ---------------------------------------------------------------------------


async def usage(
    db: AsyncSession, now: datetime, clickhouses: dict[str, ClickHouse]
) -> dict[str, Any]:
    since = (now - timedelta(days=29)).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (
        await db.execute(
            select(UsageHourly.hour, Org.plan, func.sum(UsageHourly.decisions))
            .join(Site, Site.id == UsageHourly.site_id)
            .join(Org, Org.id == Site.org_id)
            .where(UsageHourly.hour >= since)
            .group_by(UsageHourly.hour, Org.plan)
        )
    ).all()
    days = _days(now, 30)
    daily = {d: 0 for d in days}
    per_plan: Counter[str] = Counter()
    for hour, plan, n in rows:
        daily[_day(hour)] = daily.get(_day(hour), 0) + int(n or 0)
        per_plan[normalize_plan(plan)] += int(n or 0)

    top = (
        await db.execute(
            select(Site.id, Site.name, Org.id, Org.name, Org.plan, func.sum(UsageHourly.decisions))
            .join(Site, Site.id == UsageHourly.site_id)
            .join(Org, Org.id == Site.org_id)
            .where(UsageHourly.hour >= since)
            .group_by(Site.id, Site.name, Org.id, Org.name, Org.plan)
            .order_by(func.sum(UsageHourly.decisions).desc())
            .limit(50)
        )
    ).all()

    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    mtd = (
        await db.execute(
            select(Org.id, Org.name, Org.plan, func.sum(UsageHourly.decisions))
            .join(Site, Site.org_id == Org.id)
            .join(UsageHourly, UsageHourly.site_id == Site.id)
            .where(UsageHourly.hour >= month_start)
            .group_by(Org.id, Org.name, Org.plan)
        )
    ).all()
    near = []
    for oid, name, plan, n in mtd:
        included = plan_spec(plan).included_decisions
        pct = round(100 * int(n or 0) / included, 1) if included else None
        if pct is not None and pct >= NEAR_LIMIT_PCT:
            near.append(
                {
                    "org_id": oid,
                    "org": name,
                    "plan": normalize_plan(plan),
                    "decisions": int(n),
                    "included": included,
                    "pct": pct,
                }
            )
    near.sort(key=lambda r: -r["pct"])

    return {
        "decisions_30d": sum(daily.values()),
        "daily": [{"date": d, "decisions": daily[d]} for d in days],
        "by_plan": [{"plan": p, "decisions": n} for p, n in per_plan.most_common()],
        "top_sites": [
            {
                "site_id": sid,
                "site": sname,
                "org_id": oid,
                "org": oname,
                "plan": normalize_plan(plan),
                "decisions": int(n or 0),
            }
            for sid, sname, oid, oname, plan, n in top
        ],
        "near_limit": near,
        "near_limit_pct": NEAR_LIMIT_PCT,
        "crawl_ledger": await crawl_ledger_totals(clickhouses, now),
    }


async def crawl_ledger_totals(
    clickhouses: dict[str, ClickHouse], now: datetime, days: int = 30
) -> dict[str, Any]:
    """Pay-per-crawl (beta) over every site: what would be billed, and the commission."""
    if not clickhouses:
        return _unavailable("no ClickHouse configured")
    since = (now - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    sql = (
        f"SELECT outcome, {weighted()} AS requests, "
        f"sum(price_micros * {WEIGHT}) AS micros "
        "FROM crawl_ledger WHERE ts >= toDateTime({from:String}) GROUP BY outcome FORMAT JSON"
    )
    outcomes: Counter[str] = Counter()
    micros: Counter[str] = Counter()
    errors = []
    for region, ch in sorted(clickhouses.items()):
        try:
            for row in await ch.rows(sql, {"from": since}):
                outcomes[row["outcome"]] += int(float(row["requests"]))
                micros[row["outcome"]] += int(float(row["micros"]))
        except (ClickHouseError, httpx.HTTPError) as exc:
            errors.append(f"{region}: {str(exc)[:200]}")
    if errors and not outcomes:
        return _unavailable("; ".join(errors))
    billable = micros.get("charged", 0) + micros.get("would_charge", 0)
    return {
        "available": True,
        "days": days,
        "currency": "usd",
        "requests": dict(outcomes),
        "amount_micros": dict(micros),
        "billable_micros": billable,
        "commission_pct": PAY_PER_CRAWL_COMMISSION_PCT,
        "commission_micros": billable * PAY_PER_CRAWL_COMMISSION_PCT // 100,
        "errors": errors,
    }


#: Months of pay-per-crawl statements the revenue view lists (newest first).
PPC_MONTHS = 6


async def pay_per_crawl_months(
    clickhouses: dict[str, ClickHouse], now: datetime, months: int = PPC_MONTHS
) -> dict[str, Any]:
    """Pay-per-crawl stage 0, per month over every site and region: what the
    sites' statements would bill (signed, verified, charged requests with a
    receipt — services/crawl_statements.BILLABLE) and Fencepost's commission.
    Informational: settlement is not live, nothing here was paid."""
    keys = recent_months(now, months)
    if not clickhouses:
        return _unavailable("no ClickHouse configured")
    since, _ = month_window(keys[-1])
    sql = (
        f"SELECT formatDateTime(toStartOfMonth(ts), '%Y-%m') AS month, {weighted()} AS requests, "
        f"sum(price_micros * {WEIGHT}) AS micros, uniqExact(site_id) AS sites "
        f"FROM crawl_ledger WHERE ts >= toDateTime({{from:String}}) AND {BILLABLE} "
        "GROUP BY month FORMAT JSON"
    )
    per: dict[str, dict[str, int]] = {k: {"requests": 0, "micros": 0, "sites": 0} for k in keys}
    errors = []
    answered = False
    for region, ch in sorted(clickhouses.items()):
        try:
            rows = await ch.rows(sql, {"from": since.strftime("%Y-%m-%d %H:%M:%S")})
            answered = True
        except (ClickHouseError, httpx.HTTPError) as exc:
            errors.append(f"{region}: {str(exc)[:200]}")
            continue
        for row in rows:
            bucket = per.get(str(row["month"]))
            if bucket is None:
                continue
            bucket["requests"] += int(float(row["requests"]))
            bucket["micros"] += int(float(row["micros"]))
            bucket["sites"] += int(float(row["sites"]))  # a site lives in one region only
    if not answered:
        return _unavailable("; ".join(errors))
    return {
        "available": True,
        "settlement": "not_live",
        "currency": "usd",
        "commission_pct": PAY_PER_CRAWL_COMMISSION_PCT,
        "months": [
            {
                "month": k,
                "requests": per[k]["requests"],
                "gross_micros": per[k]["micros"],
                "commission_micros": commission_micros(per[k]["micros"]),
                "sites": per[k]["sites"],
            }
            for k in keys
        ],
        "errors": errors,
    }


# --- system --------------------------------------------------------------------------


async def system(
    db: AsyncSession,
    now: datetime,
    clickhouses: dict[str, ClickHouse],
    decide_url: str,
    scheduler: bool,
    http: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    from fencepost_control.admin.logbuffer import recent_errors

    t0 = time.perf_counter()
    await db.execute(text("SELECT 1"))
    db_ms = round((time.perf_counter() - t0) * 1000, 1)

    decide: dict[str, Any]
    if not decide_url:
        decide = _unavailable("FENCEPOST_DECIDE_URL is not set")
    else:
        t0 = time.perf_counter()
        try:
            client = http or httpx.AsyncClient(timeout=3)
            try:
                resp = await client.get(decide_url.rstrip("/") + "/healthz")
            finally:
                if http is None:
                    await client.aclose()
            decide = {
                "available": True,
                "ok": resp.status_code == 200,
                "status": resp.status_code,
                "ms": round((time.perf_counter() - t0) * 1000, 1),
            }
        except httpx.HTTPError as exc:
            decide = {"available": True, "ok": False, "error": str(exc)[:200]}

    pipeline = []
    for region, ch in sorted(clickhouses.items()):
        try:
            rows = await ch.rows(
                f"SELECT toUnixTimestamp(max(ts)) AS last, {weighted()} AS n FROM events "
                "WHERE ts >= now() - INTERVAL 1 DAY FORMAT JSON"
            )
            last = int(float(rows[0]["last"])) if rows and int(float(rows[0]["n"])) else None
            lag = round(now.timestamp() - last) if last else None
            pipeline.append(
                {
                    "region": region,
                    "ok": True,
                    "last_event_lag_s": lag,
                    "events_24h": int(float(rows[0]["n"])) if rows else 0,
                }
            )
        except (ClickHouseError, httpx.HTTPError, KeyError, ValueError) as exc:
            pipeline.append({"region": region, "ok": False, "error": str(exc)[:200]})

    queue = dict(
        (
            await db.execute(
                select(LegalBroadcastRecipient.status, func.count()).group_by(
                    LegalBroadcastRecipient.status
                )
            )
        ).all()
    )
    return {
        "control": {"ok": True, "db_ms": db_ms},
        "decide": decide,
        "pipeline": pipeline if clickhouses else _unavailable("no ClickHouse configured"),
        "scheduler": scheduler,
        "broadcast_queue": queue,
        "errors": recent_errors(),
    }
