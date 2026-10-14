package events

import (
	"context"
	"encoding/json"
	"log/slog"
	"strings"
	"time"

	"github.com/segmentio/kafka-go"
)

// Sink destinations, selected with the EVENTS_SINK env var.
//
// "clickhouse" (the default) inserts straight into the analytics store, which
// is all a single-PoP deployment needs. "kafka" publishes to Redpanda and
// lets the scorer own the insert — that path also builds shared reputation.
// "both" mirrors to each, which is how a deployment migrates between them
// without losing events.
const (
	SinkClickHouse = "clickhouse"
	SinkKafka      = "kafka"
	SinkBoth       = "both"
)

// ParseSink normalises an EVENTS_SINK value; anything unrecognised (including
// empty) falls back to ClickHouse, the behaviour deployments already have.
func ParseSink(v string) string {
	switch strings.ToLower(strings.TrimSpace(v)) {
	case SinkKafka:
		return SinkKafka
	case SinkBoth:
		return SinkBoth
	default:
		return SinkClickHouse
	}
}

// publisher is the slice of kafka.Writer the sink uses, so tests can swap in
// a recorder instead of a broker.
type publisher interface {
	WriteMessages(ctx context.Context, msgs ...kafka.Message) error
	Close() error
}

// kafkaWriter publishes event rows to a topic. Writes are already batched by
// the caller and time-boxed here, so a slow or absent broker can never hold
// up the event worker — a failed batch is logged and dropped, exactly like a
// failed ClickHouse insert.
type kafkaWriter struct {
	w     publisher
	topic string
}

func newKafkaWriter(brokers []string, topic string) *kafkaWriter {
	return &kafkaWriter{
		topic: topic,
		w: &kafka.Writer{
			Addr:         kafka.TCP(brokers...),
			Topic:        topic,
			Balancer:     &kafka.LeastBytes{},
			BatchTimeout: 50 * time.Millisecond,
			Async:        false, // the sink's own worker already batches
			RequiredAcks: kafka.RequireOne,
		},
	}
}

func (k *kafkaWriter) publish(batch []json.RawMessage) {
	msgs := make([]kafka.Message, 0, len(batch))
	for _, e := range batch {
		msgs = append(msgs, kafka.Message{Value: e})
	}
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := k.w.WriteMessages(ctx, msgs...); err != nil {
		slog.Warn("events: kafka publish failed", "err", err, "batch", len(batch), "topic", k.topic)
		return
	}
	slog.Debug("events: published to kafka", "batch", len(batch), "topic", k.topic)
}

func (k *kafkaWriter) Close() {
	if k.w != nil {
		_ = k.w.Close()
	}
}
