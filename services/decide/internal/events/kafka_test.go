package events

import (
	"context"
	"encoding/json"
	"errors"
	"sync"
	"testing"

	"github.com/segmentio/kafka-go"
)

// recorder is a publisher that keeps what it was asked to write.
type recorder struct {
	mu     sync.Mutex
	msgs   []kafka.Message
	err    error
	closed bool
}

func (r *recorder) WriteMessages(_ context.Context, msgs ...kafka.Message) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.err != nil {
		return r.err
	}
	r.msgs = append(r.msgs, msgs...)
	return nil
}

func (r *recorder) Close() error {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.closed = true
	return nil
}

func (r *recorder) count() int {
	r.mu.Lock()
	defer r.mu.Unlock()
	return len(r.msgs)
}

func TestParseSink(t *testing.T) {
	cases := map[string]string{
		"":            SinkClickHouse,
		"clickhouse":  SinkClickHouse,
		"nonsense":    SinkClickHouse,
		"kafka":       SinkKafka,
		"  KAFKA  ":   SinkKafka,
		"both":        SinkBoth,
		"Both":        SinkBoth,
		"CLICKHOUSE ": SinkClickHouse,
	}
	for in, want := range cases {
		if got := ParseSink(in); got != want {
			t.Errorf("ParseSink(%q) = %q, want %q", in, got, want)
		}
	}
}

func TestKafkaWriterPublishesOneMessagePerEvent(t *testing.T) {
	rec := &recorder{}
	k := &kafkaWriter{w: rec, topic: "fencepost.events"}

	batch := []json.RawMessage{
		json.RawMessage(`{"request_id":"a"}`),
		json.RawMessage(`{"request_id":"b"}`),
	}
	k.publish(batch)

	if rec.count() != 2 {
		t.Fatalf("published %d messages, want 2", rec.count())
	}
	// Rows go over the wire verbatim — the scorer parses the same JSON the
	// ClickHouse sink would have inserted.
	if string(rec.msgs[0].Value) != `{"request_id":"a"}` {
		t.Errorf("message value = %s, want the untouched event row", rec.msgs[0].Value)
	}
}

func TestKafkaWriterPublishFailureIsSwallowed(t *testing.T) {
	rec := &recorder{err: errors.New("broker down")}
	k := &kafkaWriter{w: rec, topic: "t"}

	// Must not panic and must not block: a broker outage can never fail a
	// customer request.
	k.publish([]json.RawMessage{json.RawMessage(`{"request_id":"a"}`)})
}

func TestSinkRoutesByDestination(t *testing.T) {
	cases := []struct {
		sink          string
		wantPublished bool
	}{
		{SinkClickHouse, false},
		{SinkKafka, true},
		{SinkBoth, true},
	}
	for _, c := range cases {
		rec := &recorder{}
		s := &Sink{
			ch:    make(chan json.RawMessage, 8),
			sink:  c.sink,
			ring:  make([]json.RawMessage, ringSize),
			done:  make(chan struct{}),
			kafka: &kafkaWriter{w: rec, topic: "t"},
		}
		if c.sink == SinkClickHouse {
			s.kafka = nil
		}
		s.ship([]json.RawMessage{json.RawMessage(`{"request_id":"x"}`)})

		if got := rec.count() > 0; got != c.wantPublished {
			t.Errorf("sink %q published=%v, want %v", c.sink, got, c.wantPublished)
		}
		if s.total != 1 {
			t.Errorf("sink %q counted %d events, want 1", c.sink, s.total)
		}
	}
}

func TestNewSinkWithDefaultsTopicAndIgnoresKafkaWithoutBrokers(t *testing.T) {
	s := NewSinkWith("", SinkKafka, nil, "")
	defer s.Close()
	if s.kafka != nil {
		t.Error("no brokers configured must leave the kafka writer unset")
	}

	s2 := NewSinkWith("", SinkKafka, []string{"localhost:19092"}, "")
	defer s2.Close()
	if s2.kafka == nil || s2.kafka.topic != "fencepost.events" {
		t.Errorf("want the default topic, got %+v", s2.kafka)
	}
}
