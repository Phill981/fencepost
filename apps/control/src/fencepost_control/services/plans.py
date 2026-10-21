"""Plan catalogue, feature matrix, Stripe lookup keys, VAT and proration estimates.

The ONE place that says what a plan costs and what it may do (GTM strategy,
2026-10: request volume + feature gating). Pure functions only; shared by the
Stripe gateways (services/billing.py, services/fake_stripe.py), the webhook
handler (services/jobs.py), the billing API, every gated endpoint
(api/deps.py ``require_feature``) and the dashboard, which reads the same
matrix from ``/api/v1/plan`` / ``/api/v1/billing`` / ``/auth/me`` and embeds
:func:`catalog` at build time (apps/dashboard/src/lib/plans/catalog.json,
kept in sync by tests/test_plans.py). The dashboard mirrors ``tax_treatment``
in apps/dashboard/src/lib/api/fakeStripe.ts for the live checkout preview;
the numbers on an invoice always come from here (or from Stripe Tax when live).

Numbers chosen inside the strategy's ranges (the owner can raise them here):
Starter 29 EUR (range 29-49), Growth 149 EUR (149-199), Agency from 399 EUR,
overage 12 EUR per additional 1M requests (10-15), pay-per-crawl commission
15 % (15-20). "Requests" are classified requests = decisions: the metered
unit stays the decisions counter (services/usage.py).
"""

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class PlanSpec:
    name: str
    price_eur: int  # monthly, in euros
    max_sites: int | None  # None = unlimited
    included_decisions: int  # classified requests per month ("requests" in the UI)
    #: "from 399 EUR": the listed price is the entry price of a negotiated tier.
    price_from: bool = False
    audience: str = ""


PLANS: dict[str, PlanSpec] = {
    "free": PlanSpec("free", 0, 1, 50_000, audience="indie devs, side projects"),
    "starter": PlanSpec("starter", 29, 3, 500_000, audience="SaaS and content sites"),
    "growth": PlanSpec(
        "growth", 149, 10, 5_000_000, audience="mid-size publishers and e-commerce"
    ),
    "agency": PlanSpec(
        "agency", 399, None, 15_000_000, price_from=True, audience="agencies and enterprise"
    ),
}

#: Plans that are sold through Stripe (free never has a subscription).
PAID_PLANS = ("starter", "growth", "agency")

#: Plan ids that were renamed; stored values are mapped on read
#: (:func:`normalize_plan`) and rewritten once by migration a9c4e7f2b1d0.
LEGACY_PLAN_ALIASES = {"scale": "agency"}

#: The plan a new org runs for ``Settings.trial_days`` without a card
#: (services/accounts.py): zero-friction entry, enforcement included.
TRIAL_PLAN = "growth"

#: Overage on paid plans: 12 EUR per additional 1M requests, pro-rated to the
#: cent (never a started-block charge). Fail-open: a plan's volume is never a
#: cutoff; traffic keeps being classified and the surplus is billed in arrears.
OVERAGE_CENTS_PER_1M = 1_200

#: Pay-per-crawl (beta): Fencepost keeps this share of every settled toll.
#: Settlement is not live; the number is shown in the product and the terms.
PAY_PER_CRAWL_COMMISSION_PCT = 15

#: Stripe Price lookup keys. Create one recurring monthly EUR price per paid
#: plan with exactly these lookup keys (apps/control/README.md, "Going live").
LOOKUP_KEY_PREFIX = "fencepost_"
LOOKUP_KEY_SUFFIX = "_monthly"
#: Optional metered price (attached to the `fencepost_decisions` meter).
METERED_LOOKUP_KEY = "fencepost_decisions_metered"


def normalize_plan(value: str | None) -> str:
    """A stored plan id (possibly a legacy one) as a current catalogue id."""
    plan = LEGACY_PLAN_ALIASES.get(value or "", value or "")
    return plan if plan in PLANS else "free"


def plan_spec(value: str | None) -> PlanSpec:
    return PLANS[normalize_plan(value)]


def overage_cost_cents(plan: str, decisions: int) -> int:
    spec = plan_spec(plan)
    if spec.name not in PAID_PLANS:
        return 0  # free has no card: nothing to bill, nothing cut off either
    over = max(0, decisions - spec.included_decisions)
    if over == 0:
        return 0
    return -(-over * OVERAGE_CENTS_PER_1M // 1_000_000)  # ceil to the cent


def lookup_key(plan: str) -> str:
    return f"{LOOKUP_KEY_PREFIX}{normalize_plan(plan)}{LOOKUP_KEY_SUFFIX}"


def plan_for_lookup_key(key: str | None) -> str | None:
    if not key or not key.startswith(LOOKUP_KEY_PREFIX) or not key.endswith(LOOKUP_KEY_SUFFIX):
        return None
    plan = LEGACY_PLAN_ALIASES.get(
        key[len(LOOKUP_KEY_PREFIX) : -len(LOOKUP_KEY_SUFFIX)],
        key[len(LOOKUP_KEY_PREFIX) : -len(LOOKUP_KEY_SUFFIX)],
    )
    return plan if plan in PAID_PLANS else None


def plan_rank(plan: str) -> int:
    plan = LEGACY_PLAN_ALIASES.get(plan, plan)
    return list(PLANS).index(plan) if plan in PLANS else -1


# --------------------------------------------------------------------------
# Feature matrix. ``min_plan`` is the lowest plan that has the feature; every
# higher plan inherits it. ``kind`` "note" rows are promises in the copy (SLA,
# dedicated EU compute) with nothing to enforce in code.
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class FeatureSpec:
    key: str
    min_plan: str
    kind: str = "feature"  # feature | note
    #: What the gate protects, for the 402 message and the docs.
    label: str = ""


FEATURES: dict[str, FeatureSpec] = {
    f.key: f
    for f in (
        # Free is monitor-only: the compiler refuses enforce mode and decide is
        # served a monitor-only policy as a second guard (api/internal.py).
        FeatureSpec("enforce", "starter", label="Enforcement (block, limit, cache, tarpit)"),
        FeatureSpec("analytics_export", "starter", label="GA4 / Plausible bot-filter exports"),
        # Email and Slack together: Slack is a webhook POST, gating it separately
        # would only buy friction on the cheapest paid tier.
        FeatureSpec("alerts", "starter", label="Alert rules with email and Slack destinations"),
        FeatureSpec(
            "pay_per_crawl", "growth", label="Pay-per-crawl (beta): charge rules and the ledger"
        ),
        FeatureSpec("benchmarks", "growth", label="Benchmarks and industry recommendations"),
        FeatureSpec("portfolio", "agency", label="Multi-tenant portfolio dashboard"),
        FeatureSpec("white_label", "agency", label="White-label client reports"),
        FeatureSpec("sla", "agency", kind="note", label="SLA"),
        FeatureSpec("eu_compute", "agency", kind="note", label="Dedicated EU compute"),
    )
}


def plan_allows(plan: str, feature: str) -> bool:
    return plan_rank(plan) >= plan_rank(FEATURES[feature].min_plan)


def required_plan(feature: str) -> str:
    return FEATURES[feature].min_plan


def entitlements(plan: str) -> dict[str, bool]:
    return {key: plan_allows(plan, key) for key in FEATURES}


def upgrade_url(plan: str) -> str:
    """Where an upgrade hint sends the user: the Billing screen opening that checkout."""
    return f"/billing?checkout={plan}"


def plan_required_detail(plan: str, feature: str) -> dict[str, Any]:
    """The ``detail`` of a 402 plan gate (api/deps.py ``require_feature``).

    One shape for every gated endpoint so the dashboard can render the same
    upgrade hint: ``error`` is the stable discriminator, ``message`` the human
    text, ``upgrade_url`` never a dead end.
    """
    current = normalize_plan(plan)
    needed = required_plan(feature)
    spec = FEATURES[feature]
    return {
        "error": "plan_required",
        "feature": feature,
        "plan": current,
        "required_plan": needed,
        "message": (
            f"{spec.label} is part of the {needed.capitalize()} plan and up; "
            f"this organization is on {current.capitalize()}. Upgrade in Billing."
        ),
        "upgrade_url": upgrade_url(needed),
    }


def monitor_only(compiled: dict[str, Any]) -> dict[str, Any]:
    """The policy with every enforce mode turned into monitor (free plan guard)."""
    out = dict(compiled)
    out["default_mode"] = "monitor"
    out["routes"] = [
        {**route, "mode": "monitor"} if route.get("mode") == "enforce" else route
        for route in compiled.get("routes") or []
    ]
    return out


def policy_features(draft: dict[str, Any]) -> set[str]:
    """Feature keys a policy draft needs: enforce modes and charge actions."""
    needed: set[str] = set()
    routes = draft.get("routes") or []
    if draft.get("default_mode") == "enforce" or any(r.get("mode") == "enforce" for r in routes):
        needed.add("enforce")
    actions = [draft.get("default_actions") or {}, draft.get("family_actions") or {}]
    actions += [r.get("actions") or {} for r in routes]
    if draft.get("charge") or any("charge" in a.values() for a in actions):
        needed.add("pay_per_crawl")
    return needed


def plan_out(name: str) -> dict[str, Any]:
    spec = PLANS[name]
    return {
        "id": name,
        "name": name.capitalize(),
        "price_eur": spec.price_eur,
        "price_from": spec.price_from,
        "max_sites": spec.max_sites,
        "included_requests": spec.included_decisions,
        "audience": spec.audience,
        "features": entitlements(name),
    }


def catalog(trial_days: int = 14) -> dict[str, Any]:
    """The plan catalogue as the dashboard consumes it (JSON-serialisable)."""
    return {
        "plans": [plan_out(name) for name in PLANS],
        "features": [
            {"key": f.key, "min_plan": f.min_plan, "kind": f.kind, "label": f.label}
            for f in FEATURES.values()
        ],
        "paid_plans": list(PAID_PLANS),
        "trial_plan": TRIAL_PLAN,
        "trial_days": trial_days,
        "overage_cents_per_1m": OVERAGE_CENTS_PER_1M,
        "commission_pct": PAY_PER_CRAWL_COMMISSION_PCT,
    }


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
_VAT_RE = re.compile(r"^[A-Z]{2}[0-9A-Z]{2,13}\Z")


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
        credit_cents=round(plan_spec(old_plan).price_eur * 100 * fraction),
        charge_cents=round(plan_spec(new_plan).price_eur * 100 * fraction),
    )


def add_month(dt: datetime) -> datetime:
    """Same day next month, clamped to the month's last day (Stripe's billing anchor rule)."""
    year, month = (dt.year + 1, 1) if dt.month == 12 else (dt.year, dt.month + 1)
    return dt.replace(year=year, month=month, day=min(dt.day, monthrange(year, month)[1]))


if __name__ == "__main__":  # `python -m fencepost_control.services.plans` prints the catalogue
    import json

    print(json.dumps(catalog(), indent=2))
