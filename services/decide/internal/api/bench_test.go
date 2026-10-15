package api

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"

	sdktrace "go.opentelemetry.io/otel/sdk/trace"
)

// benchDecide drives POST /v1/decide through the full router (license JWT
// check, JSON decode, scoring, policy, JSON encode) in-process, without a
// network round trip, so the number is the handler's own cost.
func benchDecide(b *testing.B) {
	store, err := tables.Load("", "")
	if err != nil {
		b.Fatal(err)
	}
	sink := events.NewSink("")
	defer sink.Close()
	s := &Server{
		JWTSecret: []byte("test-secret"),
		Tables:    store,
		Policies:  policy.NewProvider("", ""),
		Keys:      license.NewKeyValidator("", ""),
		Limiter:   ratelimit.NewMemory(),
		Sink:      sink,
		Meter:     events.NewMeter(nil),
	}
	h := s.Router()
	jwt, err := license.Issue(s.JWTSecret, "site_dev", "growth", store.Current().Version, time.Now())
	if err != nil {
		b.Fatal(err)
	}
	body, _ := json.Marshal(map[string]any{
		"site": "site_dev", "rid": "r1", "ip": "203.0.113.9", "method": "GET",
		"path": "/blog/post?x=1",
		"ua":   "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
		"hdr":  [][2]string{{"accept", "text/html"}, {"accept-language", "en-US"}},
	})
	auth := "Bearer " + jwt

	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		req := httptest.NewRequest(http.MethodPost, "/v1/decide", bytes.NewReader(body))
		req.Header.Set("Authorization", auth)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		if w.Code != http.StatusOK {
			b.Fatalf("status %d: %s", w.Code, w.Body)
		}
	}
}

// BenchmarkDecideTracingDisabled is the default deployment: no
// OTEL_EXPORTER_OTLP_ENDPOINT. Must match the pre-tracing handler.
func BenchmarkDecideTracingDisabled(b *testing.B) { benchDecide(b) }

// BenchmarkDecideTracingUnsampled has tracing on with the real OTLP/HTTP
// exporter (pointed at a closed port) and ratio 0: every request pays the
// span start + sampling decision, none is recorded or exported. This is what
// ~99 % of requests cost at the default 0.01 ratio.
func BenchmarkDecideTracingUnsampled(b *testing.B) {
	shutdown := telemetry.Setup(context.Background(), telemetry.Config{
		Endpoint: "http://127.0.0.1:1", SampleArg: "0", Environment: "bench",
	})
	defer shutdown(context.Background())
	benchDecide(b)
}

// BenchmarkDecideTracingSampled records every request (decide.evaluate +
// license.verify with all attributes) into a discarding exporter, for the
// cost of the ~1 % that are sampled.
func BenchmarkDecideTracingSampled(b *testing.B) {
	shutdown := telemetry.Setup(context.Background(), telemetry.Config{
		Exporter: discard{}, SampleArg: "1", Environment: "bench",
	})
	defer shutdown(context.Background())
	benchDecide(b)
}

type discard struct{}

func (discard) ExportSpans(context.Context, []sdktrace.ReadOnlySpan) error { return nil }
func (discard) Shutdown(context.Context) error                             { return nil }
