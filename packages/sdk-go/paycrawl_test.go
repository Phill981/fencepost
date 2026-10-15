package fencepost

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

const body402 = "Payment required (Fencepost pay-per-crawl, beta).\nRetry with crawler-max-price.\n"

func paymentRequired() map[string]any {
	return map[string]any{
		"verdict": "block", "status": 402, "ttl": 0, "mode": "enforce",
		"family": "openai:gptbot", "verified": true,
		"headers": map[string]string{"crawler-price": "USD 0.002"},
		"body":    body402,
		"charge":  map[string]any{"outcome": "payment_required", "price_usd": 0.002, "currency": "USD", "beta": true},
	}
}

func chargedAllow() map[string]any {
	return map[string]any{
		"verdict": "allow", "status": 200, "ttl": 0, "mode": "enforce",
		"family": "openai:gptbot", "verified": true, "charged": true,
		"headers": map[string]string{"crawler-charged": "USD 0.002"},
		"charge":  map[string]any{"outcome": "charged", "price_usd": 0.002, "currency": "USD", "beta": true},
	}
}

const gptbotUA = "Mozilla/5.0; compatible; GPTBot/1.2"

func TestPayCrawlPriceHeadersForwarded(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(chargedAllow())
	c := newTestClient(t, a, Config{Mode: "enforce"})
	for _, h := range [][2]string{{"Crawler-Max-Price", "USD 0.01"}, {"crawler-exact-price", "USD 0.002"}} {
		c.Decide(newReq("GET", "/blog/x", gptbotUA, h[0], h[1]))
		want := [2]string{strings.ToLower(h[0]), h[1]}
		found := false
		for _, p := range a.lastDecide(t).Hdr {
			found = found || p == want
		}
		if !found {
			t.Errorf("%v not in hdr %v", want, a.lastDecide(t).Hdr)
		}
	}
}

func TestPayCrawl402(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(paymentRequired())
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/blog/x", gptbotUA))
	rid := rec.Header().Get(HeaderRequestID)
	if reached || rec.Code != 402 || rid == "" {
		t.Fatalf("code=%d reached=%v rid=%q", rec.Code, reached, rid)
	}
	if got := rec.Header().Get("crawler-price"); got != "USD 0.002" {
		t.Errorf("crawler-price = %q", got)
	}
	if body := rec.Body.String(); !strings.HasPrefix(body, body402) || !strings.Contains(body, rid) {
		t.Errorf("body = %q", body)
	}
}

func TestPayCrawlChargedAllow(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(chargedAllow())
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/blog/x", gptbotUA, "crawler-max-price", "USD 0.01"))
	if !reached || rec.Code != 200 || rec.Body.String() != "origin" {
		t.Fatalf("code=%d reached=%v", rec.Code, reached)
	}
	if got := rec.Header().Get("crawler-charged"); got != "USD 0.002" {
		t.Errorf("crawler-charged = %q", got)
	}
	if rec.Header().Get(HeaderRequestID) == "" {
		t.Error("request id missing")
	}
}

func TestPayCrawlHeaderAllowlist(t *testing.T) {
	a := newFakeAPI(t)
	v := paymentRequired()
	v["headers"] = map[string]string{
		"crawler-price":           "USD 0.002",
		"Set-Cookie":              "session=evil",
		"location":                "https://evil.test",
		"content-type":            "text/html",
		"x-fencepost-request-id":  "spoofed",
		"crawler-x\r\nset-cookie": "a=b",
		"crawler-error":           "Bad\r\nSet-Cookie: a=b",
		"crawler-note":            strings.Repeat("x", 300),
		"crawler-uni":             "café",
	}
	a.verdict(v)
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, _ := serve(c, newReq("GET", "/blog/x", gptbotUA))
	if rec.Code != 402 {
		t.Fatalf("code=%d", rec.Code)
	}
	var names []string
	for k := range rec.Header() {
		names = append(names, k)
	}
	want := map[string]bool{"Content-Type": true, "Content-Length": true, "Crawler-Price": true, HeaderRequestID: true}
	if len(names) != len(want) {
		t.Errorf("headers = %v", names)
	}
	for _, n := range names {
		if !want[n] {
			t.Errorf("unexpected header %q", n)
		}
	}
	if ct := rec.Header().Get("Content-Type"); ct != "text/plain; charset=utf-8" {
		t.Errorf("content-type = %q", ct)
	}
	if rid := rec.Header().Get(HeaderRequestID); rid == "spoofed" {
		t.Error("request id overwritten")
	}
}

func TestPayCrawlBodyCap(t *testing.T) {
	a := newFakeAPI(t)
	v := paymentRequired()
	v["body"] = strings.Repeat("x", MaxDecideBodyBytes+1)
	a.verdict(v)
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, _ := serve(c, newReq("GET", "/blog/x", gptbotUA))
	rid := rec.Header().Get(HeaderRequestID)
	if rec.Code != 402 || rec.Body.String() != "Access denied. (fencepost request "+rid+")\n" {
		t.Errorf("code=%d body=%q", rec.Code, rec.Body.String())
	}
	if got := safeDecideBody(strings.Repeat("x", MaxDecideBodyBytes)); len(got) != MaxDecideBodyBytes {
		t.Error("a body at the cap must be kept")
	}
	if safeDecideBody("a\x00b") != "" {
		t.Error("NUL must be rejected")
	}
}

func TestPayCrawlNeverCached(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(paymentRequired()) // ttl 0
	c := newTestClient(t, a, Config{Mode: "enforce"})
	c.Decide(newReq("GET", "/blog/x", gptbotUA))
	c.Decide(newReq("GET", "/blog/x", gptbotUA))
	v := chargedAllow()
	v["ttl"] = 60 // even with a ttl
	a.verdict(v)
	c.Decide(newReq("GET", "/blog/x", gptbotUA))
	c.Decide(newReq("GET", "/blog/x", gptbotUA))
	if n := a.decideCalls.Load(); n != 4 {
		t.Errorf("decide calls = %d, want 4", n)
	}
	if c.cache.len() != 0 {
		t.Error("cache should be empty")
	}
}

func TestPayCrawlMonitorAddsNothing(t *testing.T) {
	a := newFakeAPI(t)
	v := paymentRequired()
	v["mode"], v["status"] = "monitor", 200
	a.verdict(v)
	c := newTestClient(t, a, Config{Mode: "enforce"})
	rec, reached := serve(c, newReq("GET", "/blog/x", gptbotUA))
	if !reached || rec.Code != 200 {
		t.Fatalf("monitor interrupted: code=%d", rec.Code)
	}
	for k := range rec.Header() {
		if strings.HasPrefix(strings.ToLower(k), "crawler-") {
			t.Errorf("monitor added %s", k)
		}
	}
}

func TestPayCrawlEventsCarryCharged(t *testing.T) {
	a := newFakeAPI(t)
	c := newTestClient(t, a, Config{Mode: "enforce"})
	a.verdict(chargedAllow())
	for range 3 {
		c.Decide(newReq("GET", "/blog/x", gptbotUA, "crawler-max-price", "USD 0.01"))
	}
	a.verdict(paymentRequired())
	c.Decide(newReq("GET", "/blog/x", gptbotUA))
	a.verdict(map[string]any{"verdict": "block", "ttl": 0})
	c.Decide(newReq("GET", "/blog/x", gptbotUA))
	c.Close()

	var got []string
	for _, e := range a.events() {
		s := "nil"
		if e.Charged != nil {
			s = fmt.Sprint(*e.Charged)
		}
		got = append(got, s+"/"+fmt.Sprint(e.SampleRate))
	}
	want := "true/1 true/1 true/1 false/1 nil/1"
	if strings.Join(got, " ") != want {
		t.Errorf("events = %v, want %s", got, want)
	}
}

func TestPayCrawlEventJSONOmitsChargedWhenAbsent(t *testing.T) {
	raw, _ := json.Marshal(Event{Verdict: VerdictBlock})
	if strings.Contains(string(raw), "charged") {
		t.Errorf("charged must be omitted: %s", raw)
	}
	yes := true
	raw, _ = json.Marshal(Event{Verdict: VerdictAllow, Charged: &yes})
	if !strings.Contains(string(raw), `"charged":true`) {
		t.Errorf("charged missing: %s", raw)
	}
	no := false
	raw, _ = json.Marshal(Event{Verdict: VerdictBlock, Charged: &no})
	if !strings.Contains(string(raw), `"charged":false`) {
		t.Errorf("charged:false must be sent: %s", raw)
	}
}

func TestSafeDecideHeaders(t *testing.T) {
	got := safeDecideHeaders(json.RawMessage(`{"Crawler-Price":"USD 0.01","set-cookie":"a=b","crawler-":"x",
		"crawler-a b":"x","crawler-lf":"a\nb","crawler-nul":"a\u0000b","crawler-num":5}`))
	if len(got) != 1 || got["crawler-price"] != "USD 0.01" {
		t.Errorf("got %v", got)
	}
	if safeDecideHeaders(json.RawMessage(`["crawler-price"]`)) != nil || safeDecideHeaders(nil) != nil {
		t.Error("non-object must yield nothing")
	}
	many := map[string]string{}
	for i := range 20 {
		many[fmt.Sprintf("crawler-h%02d", i)] = "v"
	}
	raw, _ := json.Marshal(many)
	if n := len(safeDecideHeaders(raw)); n != MaxDecideHeaders {
		t.Errorf("kept %d, want %d", n, MaxDecideHeaders)
	}
}
