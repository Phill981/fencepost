package tables

import (
	"context"
	"os"
	"path/filepath"
	"testing"

	"go.opentelemetry.io/otel/sdk/trace/tracetest"

	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"
)

func TestReloadEmitsSpan(t *testing.T) {
	p := filepath.Join(t.TempDir(), "bots.json")
	if err := os.WriteFile(p, embeddedFixture, 0o600); err != nil {
		t.Fatal(err)
	}
	s, err := Load(p, "")
	if err != nil {
		t.Fatal(err)
	}
	exp := tracetest.NewInMemoryExporter()
	shutdown := telemetry.Setup(context.Background(), telemetry.Config{Exporter: exp, SampleArg: "0"})
	defer shutdown(context.Background())

	s.reload("sighup") // always sampled even at ratio 0
	spans := exp.GetSpans()
	if len(spans) != 1 || spans[0].Name != "tables.reload" {
		t.Fatalf("spans = %+v", spans)
	}
	got := map[string]string{}
	for _, kv := range spans[0].Attributes {
		got[string(kv.Key)] = kv.Value.Emit()
	}
	if got["trigger"] != "sighup" || got["outcome"] != "ok" || got["version"] == "" {
		t.Errorf("attributes = %v", got)
	}
}
