package events

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"go.opentelemetry.io/otel/sdk/trace/tracetest"

	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"
)

func TestShipEmitsSpanWithBatchSizeAndSink(t *testing.T) {
	exp := tracetest.NewInMemoryExporter()
	shutdown := telemetry.Setup(context.Background(), telemetry.Config{Exporter: exp, SampleArg: "1"})
	defer shutdown(context.Background())

	s := NewSink("") // memory ring
	s.Push([]json.RawMessage{json.RawMessage(`{"a":1}`), json.RawMessage(`{"a":2}`)})
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) && len(exp.GetSpans()) == 0 {
		time.Sleep(20 * time.Millisecond)
	}
	s.Close()
	spans := exp.GetSpans()
	if len(spans) == 0 || spans[0].Name != "events.ship" {
		t.Fatalf("spans = %+v", spans)
	}
	got := map[string]string{}
	for _, kv := range spans[0].Attributes {
		got[string(kv.Key)] = kv.Value.Emit()
	}
	if got["batch.size"] != "2" || got["sink"] != "memory" || got["table"] != "events" {
		t.Errorf("attributes = %v", got)
	}
}
