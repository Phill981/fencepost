package telemetry

import (
	"context"
	"net/http"
	"testing"

	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
	"go.opentelemetry.io/otel/trace"
)

func TestDisabledWithoutEndpoint(t *testing.T) {
	shutdown := Setup(context.Background(), Config{})
	if Enabled() || Tracer() != nil {
		t.Fatal("tracing must stay off without an endpoint")
	}
	if StartChild(context.Background(), "x") != nil || Recording(context.Background()) != nil {
		t.Fatal("helpers must be no-ops when off")
	}
	if err := shutdown(context.Background()); err != nil {
		t.Fatal(err)
	}
}

func TestDisabledHelpersDoNotAllocate(t *testing.T) {
	ctx := context.Background()
	allocs := testing.AllocsPerRun(1000, func() {
		if Enabled() {
			t.Fatal("on")
		}
		_ = Recording(ctx)
		_ = StartChild(ctx, "license.verify")
	})
	if allocs != 0 {
		t.Fatalf("disabled path allocates %.1f times", allocs)
	}
}

func TestBadEndpointNeverFailsBoot(t *testing.T) {
	shutdown := Setup(context.Background(), Config{Endpoint: "://not a url"})
	defer shutdown(context.Background())
	if Enabled() {
		t.Fatal("a broken exporter config must leave tracing off, not half on")
	}
}

func TestUnreachableEndpointEnablesAndShutsDown(t *testing.T) {
	shutdown := Setup(context.Background(), Config{Endpoint: "http://127.0.0.1:1", SampleArg: "0"})
	if !Enabled() {
		t.Fatal("an unreachable collector is not a setup error")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 0)
	defer cancel()
	_ = shutdown(ctx) // nothing sampled, nothing to flush
	if Enabled() {
		t.Fatal("shutdown must switch tracing off")
	}
}

func TestParseRatio(t *testing.T) {
	cases := map[string]float64{
		"": DefaultSampleRatio, "x": DefaultSampleRatio, "NaN": DefaultSampleRatio,
		"0": 0, "0.2": 0.2, "1": 1, "-3": 0, "7": 1, " 0.5 ": 0.5,
	}
	for in, want := range cases {
		if got := ParseRatio(in); got != want {
			t.Errorf("ParseRatio(%q) = %v, want %v", in, got, want)
		}
	}
}

func TestRootSamplerAlwaysRecordsOperationalSpans(t *testing.T) {
	exp := tracetest.NewInMemoryExporter()
	shutdown := Setup(context.Background(), Config{Exporter: exp, SampleArg: "0"})
	defer shutdown(context.Background())
	for _, name := range []string{"decide.evaluate", "events.ship", "tables.reload", "license.verify"} {
		_, span := Tracer().Start(context.Background(), name)
		span.End()
	}
	got := map[string]bool{}
	for _, s := range exp.GetSpans() {
		got[s.Name] = true
	}
	if !got["tables.reload"] || !got["license.verify"] {
		t.Errorf("operational roots must always be sampled: %v", got)
	}
	if got["decide.evaluate"] || got["events.ship"] {
		t.Errorf("ratio 0 must drop hot-path roots: %v", got)
	}
}

func TestMiddlewareHonoursSampledParentAndResource(t *testing.T) {
	exp := tracetest.NewInMemoryExporter()
	shutdown := Setup(context.Background(), Config{Exporter: exp, SampleArg: "0", Environment: "test"})
	defer shutdown(context.Background())

	var inner trace.Span
	h := Middleware("decide.evaluate", http.HandlerFunc(func(_ http.ResponseWriter, r *http.Request) {
		inner = Recording(r.Context())
	}))
	r, _ := http.NewRequest(http.MethodPost, "/v1/decide", nil)
	// Parent-based: a sampled remote parent wins over the 0 ratio.
	r.Header.Set("traceparent", "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01")
	h.ServeHTTP(nil, r)
	if inner == nil {
		t.Fatal("sampled parent: span must be recording inside the handler")
	}
	spans := exp.GetSpans()
	if len(spans) != 1 || spans[0].Parent.TraceID().String() != "4bf92f3577b34da6a3ce929d0e0e4736" {
		t.Fatalf("want one child of the remote parent, got %+v", spans)
	}
	attrs := map[string]string{}
	for _, kv := range spans[0].Resource.Attributes() {
		attrs[string(kv.Key)] = kv.Value.Emit()
	}
	if attrs["service.name"] != ServiceName || attrs["deployment.environment"] != "test" || attrs["service.version"] == "" {
		t.Errorf("resource = %v", attrs)
	}

	// Unsampled root: the handler sees no recording span.
	exp.Reset()
	r.Header.Del("traceparent")
	h.ServeHTTP(nil, r)
	if inner != nil || len(exp.GetSpans()) != 0 {
		t.Fatal("ratio 0 root must not record")
	}
}

var _ sdktrace.SpanExporter = (*tracetest.InMemoryExporter)(nil)
