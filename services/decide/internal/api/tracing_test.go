package api

import (
	"context"
	"net/http"
	"testing"

	"go.opentelemetry.io/otel/sdk/trace/tracetest"

	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"
)

func spanAttrs(s tracetest.SpanStub) map[string]string {
	m := map[string]string{}
	for _, kv := range s.Attributes {
		m[string(kv.Key)] = kv.Value.Emit()
	}
	return m
}

func TestDecideEmitsEvaluateAndLicenseSpans(t *testing.T) {
	exp := tracetest.NewInMemoryExporter()
	shutdown := telemetry.Setup(context.Background(), telemetry.Config{Exporter: exp, SampleArg: "1"})
	defer shutdown(context.Background())
	ts, _ := testServer(t) // router built after Setup, so the span middleware is in

	jwt, _ := getLicense(t, ts, "fp_test_dev")
	resp, code := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "rid": "r1", "ip": "203.0.113.9", "method": "GET", "path": "/blog/a",
		"ua": "Mozilla/5.0 (compatible; GPTBot/1.2; +https://openai.com/gptbot)",
	})
	if code != http.StatusOK {
		t.Fatalf("status %d", code)
	}

	byName := map[string][]tracetest.SpanStub{}
	for _, s := range exp.GetSpans() {
		byName[s.Name] = append(byName[s.Name], s)
	}
	if len(byName["decide.evaluate"]) != 1 {
		t.Fatalf("want one decide.evaluate span, got %v", byName)
	}
	ev := byName["decide.evaluate"][0]
	a := spanAttrs(ev)
	want := map[string]string{
		"site": "site_dev", "family": resp.Family, "verdict": resp.Verdict, "mode": resp.Mode,
		"fastpath": "false", "challenge_required": "false", "charge.outcome": "",
	}
	for k, v := range want {
		if a[k] != v {
			t.Errorf("decide.evaluate %s = %q, want %q (all: %v)", k, a[k], v, a)
		}
	}
	if _, ok := a["score"]; !ok {
		t.Error("decide.evaluate missing score")
	}

	// Two license.verify spans: the root one for GET /v1/license (key) and
	// the child of decide.evaluate (jwt).
	var key, jwtChild bool
	for _, s := range byName["license.verify"] {
		la := spanAttrs(s)
		switch la["license.method"] {
		case "key":
			key = la["outcome"] == "ok" && la["plan"] == "growth" && !s.Parent.IsValid()
		case "jwt":
			jwtChild = la["outcome"] == "ok" && s.Parent.SpanID() == ev.SpanContext.SpanID() &&
				!s.EndTime.After(ev.EndTime) && s.EndTime.Sub(s.StartTime) < ev.EndTime.Sub(ev.StartTime)
		}
	}
	if !key || !jwtChild {
		t.Errorf("license.verify spans wrong (key=%v jwt child=%v): %+v", key, jwtChild, byName["license.verify"])
	}
}

func TestTracingOffRouterHasNoSpanMiddleware(t *testing.T) {
	if telemetry.Enabled() {
		t.Fatal("tracing leaked from another test")
	}
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	if _, code := postDecide(t, ts, jwt, map[string]any{"ip": "203.0.113.9", "ua": "curl/8"}); code != http.StatusOK {
		t.Fatalf("status %d", code)
	}
}
