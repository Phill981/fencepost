// Package telemetry is decide's optional OpenTelemetry tracing.
//
// It is opt-in and off by default, mirroring the control plane
// (apps/control/src/fencepost_control/services/telemetry.py): with
// OTEL_EXPORTER_OTLP_ENDPOINT empty, Setup returns at once, no exporter or
// tracer provider is built, and Tracer() stays nil. Every call site checks
// Enabled()/Tracer() first, so the disabled hot path costs one atomic pointer
// load and a nil compare — no span, no context, no allocation.
//
// When an endpoint is set, spans go to <endpoint>/v1/traces over OTLP/HTTP
// (protobuf) through a BatchSpanProcessor: export happens off the request
// path, the queue is bounded (2048 spans) and drops on overflow, so a slow or
// dead collector never slows or fails a decision. Setup failures are logged
// and the service continues untraced; tracing is never a reason not to boot.
//
// Sampling is parent-based. Root spans use the ratio from
// OTEL_TRACES_SAMPLER_ARG (default 0.01, see DefaultSampleRatio), except the
// rare operational spans in alwaysSampledRoots, which are always recorded.
package telemetry

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"net/url"
	"os"
	"runtime/debug"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/sdk/resource"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/trace"
)

// ServiceName is the service.name resource attribute.
const ServiceName = "fencepost-decide"

// DefaultSampleRatio is the root-span sampling ratio when
// OTEL_TRACES_SAMPLER_ARG is unset or unusable.
//
// Why 1 %: a decision takes ~10-15 µs of CPU in-process (see the benchmark in
// internal/api/bench_test.go) and a busy PoP serves thousands per second. A
// recorded + exported span costs a few µs and ~1-2 KB on the wire, i.e. a
// large fraction of the decision itself, while the traces are near-identical
// — so 1 in 100 gives a statistically useful latency/verdict picture at a
// ~1 % overhead budget. Raise it in labs (the sim uses 0.2), lower it further
// for very large deployments.
const DefaultSampleRatio = 0.01

// Version is the service.version resource attribute. Set it at build time
// (-ldflags "-X .../internal/telemetry.Version=1.2.3"); otherwise it falls
// back to the module version or VCS revision, then "dev".
var Version = ""

// alwaysSampledRoots are root spans recorded regardless of the ratio: they
// are rare (a bot-table reload, an SDK license fetch at boot/refresh), and
// precisely the ones an operator wants to see. license.verify on
// GET /v1/license is reachable without credentials; its volume is bounded by
// the batch processor's queue, which drops rather than grows.
var alwaysSampledRoots = map[string]bool{
	"tables.reload":  true,
	"license.verify": true,
}

type holder struct{ t trace.Tracer }

var cur atomic.Pointer[holder]

// Tracer returns the live tracer, or nil when tracing is off.
func Tracer() trace.Tracer {
	if h := cur.Load(); h != nil {
		return h.t
	}
	return nil
}

// Enabled reports whether tracing is on (a nil check, safe on the hot path).
func Enabled() bool { return cur.Load() != nil }

// Config controls Setup. FromEnv builds it from the environment.
type Config struct {
	Endpoint    string // OTEL_EXPORTER_OTLP_ENDPOINT; empty disables tracing
	SampleArg   string // OTEL_TRACES_SAMPLER_ARG; root ratio 0..1
	Environment string // deployment.environment (FENCEPOST_ENVIRONMENT, default "dev")

	// Exporter replaces the OTLP exporter and exports synchronously. Tests
	// and benchmarks only; production leaves it nil.
	Exporter sdktrace.SpanExporter
}

// FromEnv reads the standard OTel variables plus FENCEPOST_ENVIRONMENT.
func FromEnv() Config {
	env := os.Getenv("FENCEPOST_ENVIRONMENT")
	if env == "" {
		env = "dev"
	}
	return Config{
		Endpoint:    strings.TrimSpace(os.Getenv("OTEL_EXPORTER_OTLP_ENDPOINT")),
		SampleArg:   os.Getenv("OTEL_TRACES_SAMPLER_ARG"),
		Environment: env,
	}
}

// Shutdown flushes buffered spans and switches tracing off.
type Shutdown func(context.Context) error

func noShutdown(context.Context) error { return nil }

// Setup wires tracing when cfg.Endpoint (or cfg.Exporter) is set. It never
// fails: problems are logged and the returned Shutdown is a no-op.
func Setup(ctx context.Context, cfg Config) (shutdown Shutdown) {
	if cfg.Endpoint == "" && cfg.Exporter == nil {
		return noShutdown
	}
	defer func() {
		if rec := recover(); rec != nil {
			slog.Error("telemetry: setup panicked; continuing without tracing", "panic", rec)
			cur.Store(nil)
			shutdown = noShutdown
		}
	}()

	ratio := ParseRatio(cfg.SampleArg)

	res, err := resource.New(ctx,
		resource.WithFromEnv(), // OTEL_RESOURCE_ATTRIBUTES, OTEL_SERVICE_NAME
		resource.WithTelemetrySDK(),
		resource.WithAttributes(
			attribute.String("service.name", ServiceName),
			attribute.String("service.version", version()),
			attribute.String("deployment.environment", cfg.Environment),
		),
	)
	if err != nil {
		// Partial resources are still usable; only log.
		slog.Warn("telemetry: resource detection incomplete", "err", err)
	}

	var proc sdktrace.TracerProviderOption
	if cfg.Exporter != nil {
		proc = sdktrace.WithSyncer(cfg.Exporter)
	} else {
		if u, err := url.Parse(cfg.Endpoint); err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
			slog.Error("telemetry: OTEL_EXPORTER_OTLP_ENDPOINT must be an http(s) URL; continuing without tracing",
				"endpoint", cfg.Endpoint)
			return noShutdown
		}
		exp, err := otlptracehttp.New(ctx,
			otlptracehttp.WithEndpointURL(strings.TrimRight(cfg.Endpoint, "/")+"/v1/traces"))
		if err != nil {
			slog.Error("telemetry: exporter setup failed; continuing without tracing",
				"endpoint", cfg.Endpoint, "err", err)
			return noShutdown
		}
		proc = sdktrace.WithBatcher(exp)
	}

	provider := sdktrace.NewTracerProvider(
		sdktrace.WithResource(res),
		sdktrace.WithSampler(sdktrace.ParentBased(rootSampler{ratio: sdktrace.TraceIDRatioBased(ratio)})),
		proc,
	)
	otel.SetTracerProvider(provider)
	otel.SetTextMapPropagator(propagation.TraceContext{})
	otel.SetErrorHandler(throttledErrors{})

	cur.Store(&holder{t: provider.Tracer("github.com/fencepost-dev/fencepost/services/decide")})
	slog.Info("telemetry: tracing enabled", "endpoint", cfg.Endpoint, "sample_ratio", ratio,
		"service", ServiceName, "version", version(), "environment", cfg.Environment)

	return func(ctx context.Context) error {
		cur.Store(nil)
		return provider.Shutdown(ctx)
	}
}

// ParseRatio reads OTEL_TRACES_SAMPLER_ARG: a ratio in [0, 1]. Empty or
// unparsable → DefaultSampleRatio; out-of-range values are clamped.
func ParseRatio(arg string) float64 {
	arg = strings.TrimSpace(arg)
	if arg == "" {
		return DefaultSampleRatio
	}
	f, err := strconv.ParseFloat(arg, 64)
	if err != nil || f != f {
		slog.Warn("telemetry: bad OTEL_TRACES_SAMPLER_ARG, using default", "value", arg,
			"default", DefaultSampleRatio)
		return DefaultSampleRatio
	}
	switch {
	case f < 0:
		return 0
	case f > 1:
		return 1
	}
	return f
}

// rootSampler applies the ratio to root spans except alwaysSampledRoots.
type rootSampler struct{ ratio sdktrace.Sampler }

func (s rootSampler) ShouldSample(p sdktrace.SamplingParameters) sdktrace.SamplingResult {
	if alwaysSampledRoots[p.Name] {
		return sdktrace.AlwaysSample().ShouldSample(p)
	}
	return s.ratio.ShouldSample(p)
}

func (s rootSampler) Description() string {
	return "FencepostRoot{" + s.ratio.Description() + ",always=tables.reload,license.verify}"
}

// Extract returns ctx carrying a W3C traceparent from h, if any, so a caller
// that traces its own request can parent decide's spans.
func Extract(ctx context.Context, h http.Header) context.Context {
	if h.Get("traceparent") == "" {
		return ctx // the common case: no propagation work, no allocation
	}
	return propagation.TraceContext{}.Extract(ctx, propagation.HeaderCarrier(h))
}

// Middleware wraps next in a root (or remote-child) server span called name.
// It must only be installed when Enabled(); unsampled requests pass through
// with their original context, so downstream recording checks stay cheap.
func Middleware(name string, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		t := Tracer()
		if t == nil {
			next.ServeHTTP(w, r)
			return
		}
		ctx, span := t.Start(Extract(r.Context(), r.Header), name, trace.WithSpanKind(trace.SpanKindServer))
		if !span.IsRecording() {
			span.End()
			next.ServeHTTP(w, r)
			return
		}
		defer span.End()
		next.ServeHTTP(w, r.WithContext(ctx))
	})
}

// StartChild starts a child span only when ctx already carries a recording
// span; otherwise it returns nil and does nothing.
func StartChild(ctx context.Context, name string) trace.Span {
	t := Tracer()
	if t == nil || !trace.SpanFromContext(ctx).IsRecording() {
		return nil
	}
	_, span := t.Start(ctx, name)
	return span
}

// Recording returns the recording span in ctx, or nil (also when off).
func Recording(ctx context.Context) trace.Span {
	if !Enabled() {
		return nil
	}
	if span := trace.SpanFromContext(ctx); span.IsRecording() {
		return span
	}
	return nil
}

func version() string {
	if Version != "" {
		return Version
	}
	if bi, ok := debug.ReadBuildInfo(); ok {
		if v := bi.Main.Version; v != "" && v != "(devel)" {
			return v
		}
		for _, s := range bi.Settings {
			if s.Key == "vcs.revision" && len(s.Value) >= 12 {
				return s.Value[:12]
			}
		}
	}
	return "dev"
}

// throttledErrors logs OTel SDK errors (typically a collector that is down)
// at most once a minute, so a dead endpoint cannot flood the service log.
type throttledErrors struct{}

var (
	errMu   sync.Mutex
	errLast time.Time
	errSkip int
)

func (throttledErrors) Handle(err error) {
	if err == nil || errors.Is(err, context.Canceled) {
		return
	}
	errMu.Lock()
	defer errMu.Unlock()
	if time.Since(errLast) < time.Minute {
		errSkip++
		return
	}
	slog.Warn("telemetry: export problem (tracing continues, requests unaffected)",
		"err", err, "suppressed", errSkip)
	errLast, errSkip = time.Now(), 0
}
