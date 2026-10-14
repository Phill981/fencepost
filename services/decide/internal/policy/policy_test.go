package policy

import (
	"net/netip"
	"testing"
)

func testPolicy() *Policy {
	return &Policy{
		Site:        "site_test",
		Version:     3,
		DefaultMode: "monitor",
		DefaultActions: map[string]string{
			"search_engine":         "allow",
			"ai_training":           "block",
			"ai_search":             "limit",
			"ai_agent":              "allow",
			"unverified_automation": "limit",
			"unknown":               "allow",
		},
		Routes: []Route{
			{Pattern: "/blog/*", Mode: "enforce", Actions: map[string]string{"ai_training": "block"}},
			{Pattern: "/api/webhooks", Mode: "enforce", Actions: map[string]string{"unverified_automation": "allow"}},
			{Pattern: "/docs/*", Actions: map[string]string{"ai_search": "cache"}},
		},
		Allowlist: []AllowEntry{
			{Kind: "ua", Value: "UptimeRobot"},
			{Kind: "ip", Value: "198.51.100.0/24"},
			{Kind: "ip", Value: "203.0.113.77"},
		},
	}
}

func TestMatchPattern(t *testing.T) {
	cases := []struct {
		pattern, path string
		want          bool
	}{
		{"/blog/*", "/blog/x", true},
		{"/blog/*", "/blog/a/b/c", true},
		{"/blog/*", "/blog", true},
		{"/blog/*", "/blogroll", false},
		{"/blog/*", "/", false},
		{"/api/webhooks", "/api/webhooks", true},
		{"/api/webhooks", "/api/webhooks/x", false},
	}
	for _, c := range cases {
		if got := MatchPattern(c.pattern, c.path); got != c.want {
			t.Errorf("MatchPattern(%q, %q) = %v, want %v", c.pattern, c.path, got, c.want)
		}
	}
}

func TestRouteOverrideWinsAndSetsMode(t *testing.T) {
	p := testPolicy()
	d := p.Decide("/blog/post-1", "ai_training")
	if d.Action != "block" {
		t.Errorf("action = %q, want block", d.Action)
	}
	if d.Mode != "enforce" {
		t.Errorf("mode = %q, want enforce (route override)", d.Mode)
	}
	if d.Rule != "route:/blog/*:ai_training" {
		t.Errorf("rule = %q, want route:/blog/*:ai_training", d.Rule)
	}
}

func TestRouteModeAppliesEvenWithoutGroupAction(t *testing.T) {
	p := testPolicy()
	// /blog/* has no ai_search action; default action applies but mode is the route's.
	d := p.Decide("/blog/post-1", "ai_search")
	if d.Action != "limit" {
		t.Errorf("action = %q, want limit (site default)", d.Action)
	}
	if d.Mode != "enforce" {
		t.Errorf("mode = %q, want enforce", d.Mode)
	}
	if d.Rule != "default:ai_search" {
		t.Errorf("rule = %q, want default:ai_search", d.Rule)
	}
}

func TestDefaultsOffRoute(t *testing.T) {
	p := testPolicy()
	d := p.Decide("/pricing", "ai_training")
	if d.Action != "block" || d.Mode != "monitor" || d.Rule != "default:ai_training" {
		t.Errorf("got %+v, want block/monitor/default:ai_training", d)
	}
	d = p.Decide("/pricing", "search_engine")
	if d.Action != "allow" {
		t.Errorf("search_engine action = %q, want allow", d.Action)
	}
	d = p.Decide("/pricing", "unknown")
	if d.Action != "allow" {
		t.Errorf("unknown action = %q, want allow", d.Action)
	}
}

func TestRouteAllowOverridesLimit(t *testing.T) {
	p := testPolicy()
	d := p.Decide("/api/webhooks", "unverified_automation")
	if d.Action != "allow" {
		t.Errorf("action = %q, want allow (route exempts webhooks)", d.Action)
	}
}

func TestMissingGroupFallsBackToBuiltins(t *testing.T) {
	p := &Policy{Site: "s", DefaultActions: map[string]string{}}
	d := p.Decide("/x", "ai_training")
	if d.Action != "block" {
		t.Errorf("action = %q, want block (builtin default)", d.Action)
	}
	if d.Mode != "monitor" {
		t.Errorf("mode = %q, want monitor (builtin default)", d.Mode)
	}
	d = p.Decide("/x", "nonexistent_group")
	if d.Action != "allow" {
		t.Errorf("action for unknown group = %q, want allow", d.Action)
	}
}

func TestAllowlist(t *testing.T) {
	p := testPolicy()
	if reason, ok := p.Allowlisted("UptimeRobot/2.0", netip.Addr{}); !ok || reason != "allowlist:ua" {
		t.Errorf("ua allowlist: got (%q, %v), want (allowlist:ua, true)", reason, ok)
	}
	if reason, ok := p.Allowlisted("x", netip.MustParseAddr("198.51.100.9")); !ok || reason != "allowlist:ip" {
		t.Errorf("cidr allowlist: got (%q, %v), want (allowlist:ip, true)", reason, ok)
	}
	if _, ok := p.Allowlisted("x", netip.MustParseAddr("203.0.113.77")); !ok {
		t.Error("exact ip allowlist: want true")
	}
	if _, ok := p.Allowlisted("Mozilla/5.0", netip.MustParseAddr("203.0.113.78")); ok {
		t.Error("non-matching request allowlisted")
	}
}

func TestDefaultPolicyShape(t *testing.T) {
	p := Default("site_dev")
	if p.Site != "site_dev" || p.DefaultMode != "monitor" {
		t.Errorf("default policy: site=%q mode=%q", p.Site, p.DefaultMode)
	}
	d := p.Decide("/blog/x", "ai_training")
	if d.Action != "block" || d.Mode != "enforce" {
		t.Errorf("default /blog/* training: got %+v, want block/enforce", d)
	}
}
