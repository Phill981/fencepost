package policy

import (
	"math"
	"strings"
)

// ActionCharge is the pay-per-crawl (beta) action: a verified crawler is
// asked to pay a per-request price (HTTP 402 + price header) and is let
// through once it declares it will pay. See internal/paycrawl for the wire
// protocol and the api package for how the verdict reaches the SDKs.
const ActionCharge = "charge"

// MaxPriceUSD bounds a per-request price; the control plane enforces the same
// 0 < price <= 1 range, decide re-checks it so a bad document can never
// produce an absurd 402.
const MaxPriceUSD = 1.0

// DefaultChargeFallback is what unbillable traffic on a charge rule gets when
// the policy names no fallback: you cannot bill a party you cannot identify.
const DefaultChargeFallback = "block"

// ChargeConfig is the site-level pay-per-crawl configuration.
//
//	"charge": {"default_price_usd": 0.002, "prices": {"ai_training": 0.005}, "fallback": "block"}
//
// Price resolution for a charging request in group G on route R:
// R.prices[G] > charge.prices[G] > charge.default_price_usd.
type ChargeConfig struct {
	DefaultPriceUSD float64            `json:"default_price_usd,omitempty"`
	Prices          map[string]float64 `json:"prices,omitempty"`
	// Fallback is the non-charge action for requests that hit a charge rule
	// but cannot be billed (unverified or spoofed identity, or a group that
	// is never chargeable). One of allow|limit|cache|tarpit|block.
	Fallback string `json:"fallback,omitempty"`
}

// Chargeable reports whether a policy group may ever be charged. Search
// engines never are (charging them trades away search visibility, and the
// control plane rejects it); unverified automation and unknown traffic have
// no identity to bill.
func Chargeable(group string) bool {
	switch group {
	case "ai_training", "ai_search", "ai_agent":
		return true
	default:
		return false
	}
}

var nonChargeActions = map[string]bool{
	"allow": true, "limit": true, "cache": true, "tarpit": true, "block": true,
}

// ChargeFallback returns the configured fallback action (default block).
func (p *Policy) ChargeFallback() string {
	if p != nil && p.Charge != nil {
		if f := strings.ToLower(strings.TrimSpace(p.Charge.Fallback)); nonChargeActions[f] {
			return f
		}
	}
	return DefaultChargeFallback
}

// USDToMicros converts a USD price to integer micro-dollars (rounded), so
// comparisons never depend on float equality. Out-of-range input → 0.
func USDToMicros(usd float64) int64 {
	if math.IsNaN(usd) || usd <= 0 || usd > MaxPriceUSD {
		return 0
	}
	return int64(math.Round(usd * 1e6))
}

func validPrice(usd float64) (int64, bool) {
	m := USDToMicros(usd)
	return m, m > 0
}

// resolveCharge fills the price and fallback of a "charge" decision. A group
// that can never be charged, or a charge with no valid price anywhere,
// degrades to the fallback action right here, so callers only ever see
// Action == "charge" together with PriceMicros > 0.
func (p *Policy) resolveCharge(d *Decision, group string, route *Route) {
	d.Fallback = p.ChargeFallback()
	if !Chargeable(group) {
		d.Action = d.Fallback
		d.Rule += ":charge_not_allowed"
		return
	}
	if route != nil {
		if m, ok := validPrice(route.Prices[group]); ok {
			d.PriceMicros = m
			return
		}
	}
	if p.Charge != nil {
		if m, ok := validPrice(p.Charge.Prices[group]); ok {
			d.PriceMicros = m
			return
		}
		if m, ok := validPrice(p.Charge.DefaultPriceUSD); ok {
			d.PriceMicros = m
			return
		}
	}
	d.Action = d.Fallback
	d.Rule += ":charge_unpriced"
}
