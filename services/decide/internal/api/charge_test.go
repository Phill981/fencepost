package api

import (
	"context"
	"encoding/json"
	"net/http"
	"regexp"
	"strings"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

const (
	gptbotIP = "20.171.206.9" // inside OpenAI's published GPTBot range
	gptbotUA = "Mozilla/5.0 (compatible; GPTBot/1.1; +https://openai.com/gptbot)"
)

func payPolicy(mode string) *policy.Policy {
	p := policy.Default("site_dev")
	p.DefaultMode = mode
	p.DefaultActions["ai_training"] = "charge"
	p.Routes = []policy.Route{
		{Pattern: "/free/*", Actions: map[string]string{"ai_training": "allow"}},
		{Pattern: "/premium/*", Actions: map[string]string{"ai_training": "charge"},
			Prices: map[string]float64{"ai_training": 0.01}},
		{Pattern: "/search/*", Actions: map[string]string{"search_engine": "charge"}},
	}
	p.Charge = &policy.ChargeConfig{DefaultPriceUSD: 0.002}
	return p
}

func chargeServer(t *testing.T, p *policy.Policy) (func(map[string]any) DecideResponse, *Server) {
	t.Helper()
	ts, s := testServer(t)
	s.Ledger = events.NewTableSink("", events.LedgerTable)
	t.Cleanup(s.Ledger.Close)
	s.Policies.Seed("site_dev", p, time.Minute)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	return func(body map[string]any) DecideResponse {
		out, code := postDecide(t, ts, jwt, body)
		if code != http.StatusOK {
			t.Fatalf("decide http %d", code)
		}
		return out
	}, s
}

func gptbot(path string, hdr ...[]string) map[string]any {
	h := [][]string{{"accept", "*/*"}}
	h = append(h, hdr...)
	return map[string]any{
		"site": "site_dev", "rid": "01JCHARGE", "ip": gptbotIP, "method": "GET",
		"path": path, "ua": gptbotUA, "hdr": h,
	}
}

func ledgerRows(t *testing.T, s *Server) []ledgerRow {
	t.Helper()
	var rows []ledgerRow
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		rows = rows[:0]
		for _, raw := range s.Ledger.Recent() {
			var r ledgerRow
			if err := json.Unmarshal(raw, &r); err != nil {
				t.Fatal(err)
			}
			rows = append(rows, r)
		}
		if len(rows) > 0 {
			return rows
		}
		time.Sleep(50 * time.Millisecond)
	}
	return rows
}

// Regression (audit M4): a crawler verified only by its published IP range
// is not billable (no signature names an operator who agreed to pay), so a
// price header alone must never buy access: it gets the 402 with a
// SignatureRequired reason, and the ledger records the payment demand.
func TestChargeIPVerifiedOnlyIsNeverLetThroughForAPrice(t *testing.T) {
	decide, s := chargeServer(t, payPolicy("enforce"))
	for _, hdr := range [][]string{{"crawler-max-price", "USD 0.01"}, {"crawler-exact-price", "USD 0.002"}} {
		out := decide(gptbot("/blog/a", hdr))
		if out.Verdict != "block" || out.Status != 402 || out.Charged {
			t.Fatalf("%v: got %+v, want block + 402", hdr, out)
		}
		if out.Headers["crawler-error"] != "SignatureRequired" || out.Headers["crawler-price"] != "USD 0.002" {
			t.Errorf("headers = %v", out.Headers)
		}
		if _, ok := out.Headers["crawler-receipt"]; ok || out.Charge.Receipt != "" || out.TTL != 0 {
			t.Errorf("no receipt and no caching for a 402: %+v", out)
		}
		if out.Charge == nil || out.Charge.Outcome != "payment_required" || out.Charge.OfferUSD == 0 ||
			!strings.HasSuffix(out.Reason, ";charge:payment_required") || !strings.Contains(out.Body, "Web Bot Auth") {
			t.Errorf("charge = %+v reason %q", out.Charge, out.Reason)
		}
	}
	rows := ledgerRows(t, s)
	if len(rows) == 0 || rows[0].Outcome != "payment_required" || rows[0].Signed != 0 || rows[0].ReceiptID != "" ||
		rows[0].Family != "openai:gptbot" || rows[0].Verified != 1 || rows[0].Route != "/blog/a" || rows[0].SampleRate != 1 {
		t.Errorf("ledger rows = %+v", rows)
	}
}

func TestChargeExactPrice(t *testing.T) {
	decide, _ := chargeServer(t, payPolicy("enforce"))
	out := decide(gptbot("/blog/a", []string{"crawler-exact-price", "USD 0.003"}))
	if out.Status != 402 || out.Headers["crawler-error"] != "InvalidCrawlerExactPrice" {
		t.Errorf("exact mismatch: got %+v", out)
	}
}

func TestChargeMissingOrInsufficientIs402WithPrice(t *testing.T) {
	decide, s := chargeServer(t, payPolicy("enforce"))
	for _, body := range []map[string]any{
		gptbot("/premium/a"),
		gptbot("/premium/a", []string{"crawler-max-price", "USD 0.005"}),
	} {
		out := decide(body)
		if out.Verdict != "block" || out.Status != 402 || out.Charged {
			t.Fatalf("got %+v, want block + 402 (the shape current SDKs enforce)", out)
		}
		if out.Headers["crawler-price"] != "USD 0.01" {
			t.Errorf("crawler-price = %q, want the route price", out.Headers["crawler-price"])
		}
		if out.Body == "" || !strings.Contains(out.Body, "crawler-max-price") {
			t.Errorf("402 body should explain how to retry, got %q", out.Body)
		}
		if out.TTL != 0 || out.Charge == nil || out.Charge.Outcome != "payment_required" {
			t.Errorf("ttl=%d charge=%+v", out.TTL, out.Charge)
		}
	}
	if rows := ledgerRows(t, s); len(rows) != 2 || rows[0].Outcome != "payment_required" {
		t.Errorf("ledger = %+v", rows)
	}
}

func TestChargeUnverifiedGetsFallback(t *testing.T) {
	p := payPolicy("enforce")
	p.Charge.Fallback = "limit"
	decide, s := chargeServer(t, p)
	body := gptbot("/blog/a", []string{"crawler-max-price", "USD 1"})
	body["ip"] = "95.216.10.10" // GPTBot UA from outside OpenAI's ranges
	out := decide(body)
	if out.Verdict == "allow" || out.Charged || out.Status == 402 || out.Headers != nil {
		t.Errorf("spoofed crawler must never be charged or let in, got %+v", out)
	}
	// A spoofer is classified unverified_automation, whose own default (limit)
	// applies before charge is even considered.
	if out.Verdict != "limit" {
		t.Errorf("verdict = %q, want limit", out.Verdict)
	}

	// A declared AI identity that did not verify, in a charging group: the
	// configured fallback applies.
	var resp DecideResponse
	resp.Reason = "policy:default:ai_training"
	dec := policy.Decision{Action: "charge", Mode: "enforce", PriceMicros: 2000, Fallback: "limit"}
	s.applyCharge(context.Background(), &resp, dec,
		score.Result{Family: "openai:gptbot", Verified: false, Group: "ai_training"},
		map[string]string{"crawler-max-price": "USD 1"}, "site_dev", &DecideRequest{Path: "/x"})
	if resp.Verdict != "limit" || resp.Status != 429 || resp.Charged || resp.Charge.Outcome != "unverified" {
		t.Errorf("unverified fallback: %+v", resp)
	}
}

func TestChargeNeverForSearchEngines(t *testing.T) {
	decide, _ := chargeServer(t, payPolicy("enforce"))
	out := decide(map[string]any{
		"site": "site_dev", "ip": "66.249.66.1", "method": "GET", "path": "/search/x",
		"ua":  "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
		"hdr": [][]string{{"crawler-max-price", "USD 1"}},
	})
	if out.Charged || out.Status == 402 || out.Charge != nil || out.Verdict != "block" {
		t.Errorf("search engine on a (misconfigured) charge rule: got %+v, want the block fallback, no charge", out)
	}
}

func TestChargeMonitorModeWouldCharge(t *testing.T) {
	decide, s := chargeServer(t, payPolicy("monitor"))
	out := decide(gptbot("/blog/a"))
	if out.Status != 200 || out.Mode != "monitor" || out.Charged || out.Headers != nil {
		t.Fatalf("monitor must pass through untouched, got %+v", out)
	}
	if out.Verdict != "block" || out.Charge == nil || out.Charge.Outcome != "would_charge" {
		t.Errorf("monitor verdict/charge = %q %+v", out.Verdict, out.Charge)
	}
	// IP-verified only: enforcement would demand payment (signature
	// required), so monitor reports that, not a charge.
	if out := decide(gptbot("/blog/a", []string{"crawler-max-price", "USD 0.01"})); out.Verdict != "block" ||
		out.Charged || out.Status != 200 || !strings.HasSuffix(out.Reason, ";charge:would_require_payment") {
		t.Errorf("monitor with a sufficient offer, unsigned: %+v", out)
	}
	rows := ledgerRows(t, s)
	if len(rows) == 0 || rows[0].Outcome != "would_charge" || rows[0].Mode != "monitor" {
		t.Errorf("ledger = %+v", rows)
	}
}

func TestChargePrecedenceFamilyOverrideAndAllowlist(t *testing.T) {
	p := payPolicy("enforce")
	p.FamilyActions = map[string]string{"openai:gptbot": "allow"}
	decide, _ := chargeServer(t, p)
	if out := decide(gptbot("/blog/a")); out.Verdict != "allow" || out.Charge != nil {
		t.Errorf("family override allow must beat the charge default, got %+v", out)
	}
	if out := decide(gptbot("/free/a")); out.Charge != nil {
		t.Errorf("route allow: %+v", out)
	}

	p2 := payPolicy("enforce")
	p2.DefaultActions["ai_training"] = "block"
	p2.FamilyActions = map[string]string{"openai:gptbot": "charge"}
	p2.Allowlist = []policy.AllowEntry{{Kind: "ip", Value: "20.171.206.0/24"}}
	decide2, _ := chargeServer(t, p2)
	if out := decide2(gptbot("/blog/a")); out.Verdict != "allow" || out.Charge != nil || !strings.HasPrefix(out.Reason, "allowlist") {
		t.Errorf("allowlist must beat a family charge, got %+v", out)
	}
	p2.Allowlist = nil
	decide3, _ := chargeServer(t, p2)
	if out := decide3(gptbot("/blog/a")); out.Status != 402 || !strings.Contains(out.Reason, "family_override:openai:gptbot") {
		t.Errorf("family override charge: %+v", out)
	}
}

var receiptRE = regexp.MustCompile(`^fpr_[a-z2-7]{24}$`)

func TestReceiptIDsAreRandomAndWellFormed(t *testing.T) {
	seen := map[string]bool{}
	for range 1000 {
		id := newReceiptID()
		if !receiptRE.MatchString(id) {
			t.Fatalf("receipt %q does not match %s", id, receiptRE)
		}
		if seen[id] {
			t.Fatalf("duplicate receipt %q", id)
		}
		seen[id] = true
	}
}

func TestChargeSignedAgentGetsReceiptInHeaderAndLedger(t *testing.T) {
	ts, s, priv, kid, origin := wbaFixture(t, true)
	s.Ledger = events.NewTableSink("", events.LedgerTable)
	t.Cleanup(s.Ledger.Close)
	p := payPolicy("enforce")
	p.DefaultActions["ai_agent"] = "charge"
	s.Policies.Seed("site_dev", p, time.Minute)
	jwt := domainJWT(t, s, "example.com")

	receipts := map[string]bool{}
	for range 2 {
		hdr := append(signedHdr(priv, kid, origin), []string{"crawler-max-price", "USD 0.01"})
		out, code := postDecide(t, ts, jwt, signedBody("95.216.10.10", "ChatGPT-User/1.0", hdr))
		if code != http.StatusOK || !out.Charged || out.Status != 200 || out.Family != "openai:chatgpt-user" {
			t.Fatalf("signed charged allow: http %d %+v", code, out)
		}
		rc := out.Headers["crawler-receipt"]
		if !receiptRE.MatchString(rc) || out.Charge.Receipt != rc {
			t.Fatalf("receipt header %q / charge.receipt %q", rc, out.Charge.Receipt)
		}
		if out.Headers["crawler-charged"] != "USD 0.002" {
			t.Errorf("crawler-charged = %q", out.Headers["crawler-charged"])
		}
		receipts[rc] = true
	}
	if len(receipts) != 2 {
		t.Errorf("each charged request needs its own receipt, got %v", receipts)
	}
	deadline := time.Now().Add(3 * time.Second)
	var rows []ledgerRow
	for time.Now().Before(deadline) && len(rows) < 2 {
		rows = ledgerRows(t, s)
		time.Sleep(20 * time.Millisecond)
	}
	if len(rows) != 2 {
		t.Fatalf("ledger rows = %+v", rows)
	}
	for _, r := range rows {
		if !receipts[r.ReceiptID] || r.Signed != 1 || r.Verified != 1 || r.Outcome != "charged" ||
			r.Currency != "USD" || r.Family != "openai:chatgpt-user" || r.Route != "/articles/1" {
			t.Errorf("ledger row = %+v (receipts %v)", r, receipts)
		}
	}

	// A signed agent without a payment intent gets the 402 and no receipt.
	out, _ := postDecide(t, ts, jwt, signedBody("95.216.10.10", "ChatGPT-User/1.0", signedHdr(priv, kid, origin)))
	if out.Status != 402 || out.Headers["crawler-receipt"] != "" || out.Charge.Receipt != "" {
		t.Errorf("402 must not carry a receipt: %+v", out)
	}
}

// domainJWT is a license for site_dev with registered domains (the dev keys
// have none, so their Web Bot Auth signatures are never bound).
func domainJWT(t *testing.T, s *Server, domains ...string) string {
	t.Helper()
	tok, err := license.IssueEntitlement(s.JWTSecret, &license.Entitlement{
		SiteID: "site_dev", Plan: "growth", Status: "active", Domains: domains,
	}, "", s.Tables.Current().Version, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	return tok
}

// Regression (audit M5): only a bound signature (nonce, @path covered, a
// registered @authority) is billable; a replayed nonce or a foreign
// authority does not verify at all.
func TestChargeNeedsABoundSignature(t *testing.T) {
	ts, s, priv, kid, origin := wbaFixture(t, true)
	s.Ledger = events.NewTableSink("", events.LedgerTable)
	t.Cleanup(s.Ledger.Close)
	p := payPolicy("enforce")
	p.DefaultActions["ai_agent"] = "charge"
	s.Policies.Seed("site_dev", p, time.Minute)
	offer := []string{"crawler-max-price", "USD 0.01"}

	// No registered domains (dev key): verified, but never bound → 402.
	devJWT, _ := getLicense(t, ts, "fp_test_dev")
	out, _ := postDecide(t, ts, devJWT, signedBody("95.216.10.10", "ChatGPT-User/1.0", append(signedHdr(priv, kid, origin), offer)))
	if !out.Verified || out.Charged || out.Headers["crawler-error"] != "SignatureRequired" {
		t.Errorf("unbound signature: %+v", out)
	}

	jwt := domainJWT(t, s, "example.com")
	hdr := append(signedHdr(priv, kid, origin), offer)
	if out, _ := postDecide(t, ts, jwt, signedBody("95.216.10.10", "ChatGPT-User/1.0", hdr)); !out.Charged {
		t.Fatalf("bound signature must be chargeable: %+v", out)
	}
	if out, _ := postDecide(t, ts, jwt, signedBody("95.216.10.10", "ChatGPT-User/1.0", hdr)); out.Verified || out.Charged {
		t.Errorf("replayed nonce must not verify: %+v", out)
	}

	other := domainJWT(t, s, "victim.org")
	if out, _ := postDecide(t, ts, other, signedBody("95.216.10.10", "ChatGPT-User/1.0", append(signedHdr(priv, kid, origin), offer))); out.Verified || out.Charged {
		t.Errorf("a signature over an unregistered @authority must not verify: %+v", out)
	}
}
