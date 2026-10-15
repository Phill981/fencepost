package policy

import (
	"encoding/json"
	"testing"
)

func chargePolicy() *Policy {
	return &Policy{
		Site:        "site_test",
		DefaultMode: "enforce",
		DefaultActions: map[string]string{
			"search_engine": "allow", "ai_training": "charge", "ai_search": "limit",
			"ai_agent": "allow", "unverified_automation": "limit", "unknown": "allow",
		},
		FamilyActions: map[string]string{"perplexity:perplexitybot": "charge"},
		Routes: []Route{
			{Pattern: "/premium/*", Actions: map[string]string{"ai_training": "charge"},
				Prices: map[string]float64{"ai_training": 0.01}},
			{Pattern: "/free/*", Actions: map[string]string{"ai_training": "allow"}},
			{Pattern: "/search/*", Actions: map[string]string{"search_engine": "charge"}},
		},
		Charge: &ChargeConfig{
			DefaultPriceUSD: 0.002, Prices: map[string]float64{"ai_search": 0.003}, Fallback: "tarpit",
		},
	}
}

func TestChargeResolvesPricePrecedence(t *testing.T) {
	p := chargePolicy()
	cases := []struct {
		path, group, family string
		action              string
		price               int64
	}{
		{"/blog/x", "ai_training", "openai:gptbot", "charge", 2_000},             // site default price
		{"/premium/a", "ai_training", "openai:gptbot", "charge", 10_000},         // route price wins
		{"/free/a", "ai_training", "openai:gptbot", "allow", 0},                  // route action wins over default charge
		{"/blog/x", "ai_search", "perplexity:perplexitybot", "charge", 3_000},    // family override, group price
		{"/premium/a", "ai_search", "perplexity:perplexitybot", "charge", 3_000}, // route has no ai_search price
		{"/blog/x", "ai_search", "spoofed:perplexity:perplexitybot", "limit", 0}, // spoofed never inherits the override
	}
	for _, c := range cases {
		d := p.Decide(c.path, c.group, c.family)
		if d.Action != c.action || d.PriceMicros != c.price {
			t.Errorf("%s %s %s: got action=%q price=%d (rule %s), want %q %d",
				c.path, c.group, c.family, d.Action, d.PriceMicros, d.Rule, c.action, c.price)
		}
		if d.Action == ActionCharge && d.Fallback != "tarpit" {
			t.Errorf("fallback = %q, want the configured tarpit", d.Fallback)
		}
	}
}

func TestChargeNeverAppliesToSearchEngines(t *testing.T) {
	d := chargePolicy().Decide("/search/x", "search_engine", "google:googlebot")
	if d.Action != "tarpit" || d.PriceMicros != 0 {
		t.Errorf("search engine on a charge rule: got %+v, want the fallback", d)
	}
}

func TestChargeWithoutPriceFallsBack(t *testing.T) {
	p := chargePolicy()
	p.Charge = nil
	d := p.Decide("/blog/x", "ai_training", "openai:gptbot")
	if d.Action != DefaultChargeFallback || d.Rule != "default:ai_training:charge_unpriced" {
		t.Errorf("unpriced charge: got %+v, want block fallback", d)
	}
	// An out-of-range price is no price at all.
	p.Charge = &ChargeConfig{DefaultPriceUSD: 5}
	if d := p.Decide("/blog/x", "ai_training", "openai:gptbot"); d.Action != "block" {
		t.Errorf("price > 1 USD must not charge, got %+v", d)
	}
}

func TestChargeConfigDecodes(t *testing.T) {
	raw := `{"site":"s","default_mode":"enforce","default_actions":{"ai_training":"charge"},
	  "routes":[{"pattern":"/p/*","actions":{"ai_agent":"charge"},"prices":{"ai_agent":0.004}}],
	  "charge":{"default_price_usd":0.002,"fallback":"limit"}}`
	var p Policy
	if err := json.Unmarshal([]byte(raw), &p); err != nil {
		t.Fatal(err)
	}
	if d := p.Decide("/p/1", "ai_agent", "x:agent"); d.Action != "charge" || d.PriceMicros != 4_000 {
		t.Errorf("route price: %+v", d)
	}
	if p.ChargeFallback() != "limit" {
		t.Errorf("fallback = %q", p.ChargeFallback())
	}
	var empty *Policy
	if empty.ChargeFallback() != "block" {
		t.Error("nil policy fallback must be block")
	}
}
