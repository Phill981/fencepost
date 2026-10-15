"""Plan catalogue, Stripe lookup keys, VAT and proration estimates.

Pure functions only; shared by the Stripe gateways (services/billing.py,
services/fake_stripe.py), the webhook handler (services/jobs.py) and the
billing API. The dashboard mirrors ``tax_treatment`` in
apps/dashboard/src/lib/api/fakeStripe.ts for the live checkout preview; the
numbers on an invoice always come from here (or from Stripe Tax when live).
"""

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class PlanSpec:
    name: str
    price_eur: int  # monthly, in euros
    max_sites: int | None  # None = unlimited
    included_decisions: int  # per month


PLANS: dict[str, PlanSpec] = {
    "free": PlanSpec("free", 0, 1, 500_000),
    "starter": PlanSpec("starter", 19, 3, 5_000_000),
    "growth": PlanSpec("growth", 79, 10, 30_000_000),
    "scale": PlanSpec("scale", 249, None, 150_000_000),
}

#: Plans that are sold through Stripe (free never has a subscription).
PAID_PLANS = ("starter", "growth", "scale")

OVERAGE_CENTS_PER_100K = 100  # €1 per 100k decisions

#: Stripe Price lookup keys. Create one recurring monthly EUR price per paid
#: plan with exactly these lookup keys (apps/control/README.md, "Going live").
LOOKUP_KEY_PREFIX = "fencepost_"
LOOKUP_KEY_SUFFIX = "_monthly"
#: Optional metered price (attached to the `fencepost_decisions` meter).
METERED_LOOKUP_KEY = "fencepost_decisions_metered"


def overage_cost_cents(plan: str, decisions: int) -> int:
    spec = PLANS[plan]
    over = max(0, decisions - spec.included_decisions)
    if over == 0:
        return 0
    blocks = -(-over // 100_000)  # ceil
    return blocks * OVERAGE_CENTS_PER_100K


def lookup_key(plan: str) -> str:
    return f"{LOOKUP_KEY_PREFIX}{plan}{LOOKUP_KEY_SUFFIX}"


def plan_for_lookup_key(key: str | None) -> str | None:
    if not key or not key.startswith(LOOKUP_KEY_PREFIX) or not key.endswith(LOOKUP_KEY_SUFFIX):
        return None
    plan = key[len(LOOKUP_KEY_PREFIX) : -len(LOOKUP_KEY_SUFFIX)]
    return plan if plan in PAID_PLANS else None


def plan_rank(plan: str) -> int:
    return list(PLANS).index(plan) if plan in PLANS else -1


# --------------------------------------------------------------------------
# VAT (estimate). The seller is Austrian; this is deliberately simple:
#   AT customer                 -> 20% Austrian VAT
#   other EU country + VAT ID   -> 0%, reverse charge (the customer accounts for VAT)
#   other EU country, no VAT ID -> 20% (Austrian rate; real OSS rates differ per country)
#   outside the EU              -> 0%, not in scope of EU VAT
# Live, Stripe Tax computes the real amounts (FENCEPOST_STRIPE_AUTOMATIC_TAX).
# --------------------------------------------------------------------------

SELLER_COUNTRY = "AT"
AT_VAT_RATE_PCT = 20

EU_COUNTRIES = frozenset(
    "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split()
)

#: VAT IDs use the country's ISO code, except Greece (EL).
_VAT_PREFIX = {"GR": "EL"}
_VAT_RE = re.compile(r"^[A-Z]{2}[0-9A-Z]{2,13}$")


@dataclass(frozen=True)
class TaxTreatment:
    rate_pct: int
    label: str
    reverse_charge: bool = False


def normalize_vat_id(vat_id: str | None) -> str:
    return re.sub(r"[\s.\-]", "", (vat_id or "")).upper()


def vat_id_valid(country: str, vat_id: str) -> bool:
    """Format check only (no VIES lookup): right country prefix, plausible length."""
    vid = normalize_vat_id(vat_id)
    prefix = _VAT_PREFIX.get(country.upper(), country.upper())
    return bool(_VAT_RE.match(vid)) and vid.startswith(prefix)


def tax_treatment(country: str | None, vat_id: str | None = None) -> TaxTreatment:
    c = (country or "").upper()
    vid = normalize_vat_id(vat_id)
    if c == SELLER_COUNTRY:
        return TaxTreatment(AT_VAT_RATE_PCT, "Austrian VAT 20% (estimate)")
    if c in EU_COUNTRIES:
        if vid and vat_id_valid(c, vid):
            return TaxTreatment(0, "EU reverse charge: VAT 0%, payable by the customer", True)
        return TaxTreatment(AT_VAT_RATE_PCT, "VAT 20% (estimate, Austrian rate)")
    return TaxTreatment(0, "No EU VAT: customer outside the EU (estimate)")


def tax_cents(net_cents: int, rate_pct: int) -> int:
    """VAT on a net amount, rounded half up to the cent (credits round symmetrically)."""
    sign = -1 if net_cents < 0 else 1
    return sign * ((abs(net_cents) * rate_pct + 50) // 100)


# --------------------------------------------------------------------------
# Proration (estimate): the unused share of the current period is credited at
# the old price and charged at the new one.
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Proration:
    credit_cents: int  # unused time on the current plan (net, >= 0)
    charge_cents: int  # remaining time on the new plan (net, >= 0)

    @property
    def net_cents(self) -> int:
        return self.charge_cents - self.credit_cents


def proration(
    old_plan: str,
    new_plan: str,
    period_start: datetime,
    period_end: datetime,
    now: datetime,
) -> Proration:
    total = (period_end - period_start).total_seconds()
    left = min(max((period_end - now).total_seconds(), 0.0), total) if total > 0 else 0.0
    fraction = left / total if total > 0 else 0.0
    return Proration(
        credit_cents=round(PLANS[old_plan].price_eur * 100 * fraction),
        charge_cents=round(PLANS[new_plan].price_eur * 100 * fraction),
    )


def add_month(dt: datetime) -> datetime:
    """Same day next month, clamped to the month's last day (Stripe's billing anchor rule)."""
    year, month = (dt.year + 1, 1) if dt.month == 12 else (dt.year, dt.month + 1)
    return dt.replace(year=year, month=month, day=min(dt.day, monthrange(year, month)[1]))
