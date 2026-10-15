package model

import (
	"bytes"
	"context"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// FeaturesTable is the ClickHouse table rows go to
// (infra/clickhouse/006_features.sql).
const FeaturesTable = "features"

// Row is one features-table row. JSON names are the column names.
type Row struct {
	TS             string               `json:"ts"` // "2006-01-02 15:04:05.000" UTC
	SiteID         string               `json:"site_id"`
	RequestID      string               `json:"request_id"`
	FeatureVersion int                  `json:"feature_version"`
	Features       [NumFeatures]float32 `json:"features"`
	RuleScore      int                  `json:"rule_score"`
	RuleBand       string               `json:"rule_band"`
	Verdict        string               `json:"verdict"`
	Mode           string               `json:"mode"`
	Family         string               `json:"family"`
	FamilyGroup    string               `json:"family_group"`
	Evidence       []string             `json:"evidence"`
	ShadowScore    *int                 `json:"shadow_score"` // null: no model loaded
	ModelID        string               `json:"model_id"`
	SampleRate     float32              `json:"sample_rate"` // weight = 1 / sampling probability
}

// Sink ships feature rows to ClickHouse in the background. It is a separate
// type from internal/events.Sink on purpose (that one is a request-event
// pipeline with Kafka routing); the contract is the same: Push never blocks,
// overflow is counted and dropped. Empty clickhouseURL keeps the last
// ringSize rows in memory (tests, local runs).
type Sink struct {
	ch     chan Row
	url    string
	client *http.Client

	mu   sync.Mutex
	ring []Row
	pos  int

	pushed, dropped, shipped, failed atomic.Int64
	done                             chan struct{}
}

const (
	sinkQueue  = 4096
	sinkRing   = 1024
	sinkBatch  = 500
	sinkFlush  = time.Second
	sinkTimout = 10 * time.Second
)

// NewSink starts the background shipper.
func NewSink(clickhouseURL string) *Sink {
	s := &Sink{
		ch:     make(chan Row, sinkQueue),
		url:    strings.TrimRight(clickhouseURL, "/"),
		client: &http.Client{Timeout: sinkTimout},
		ring:   make([]Row, 0, sinkRing),
		done:   make(chan struct{}),
	}
	go s.run()
	return s
}

// Push enqueues a row without ever blocking.
func (s *Sink) Push(r Row) {
	select {
	case s.ch <- r:
		s.pushed.Add(1)
	default:
		s.dropped.Add(1)
	}
}

// Stats reports pushed, dropped, shipped and failed row counts.
func (s *Sink) Stats() (pushed, dropped, shipped, failed int64) {
	return s.pushed.Load(), s.dropped.Load(), s.shipped.Load(), s.failed.Load()
}

// Recent returns the memory ring (memory mode only), oldest first.
func (s *Sink) Recent() []Row {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]Row, 0, len(s.ring))
	if len(s.ring) < sinkRing {
		return append(out, s.ring...)
	}
	out = append(out, s.ring[s.pos:]...)
	return append(out, s.ring[:s.pos]...)
}

// Close drains the queue and stops the worker.
func (s *Sink) Close() {
	close(s.ch)
	<-s.done
}

func (s *Sink) run() {
	defer close(s.done)
	t := time.NewTicker(sinkFlush)
	defer t.Stop()
	batch := make([]Row, 0, sinkBatch)
	flush := func() {
		if len(batch) > 0 {
			s.ship(batch)
			batch = batch[:0]
		}
	}
	for {
		select {
		case r, ok := <-s.ch:
			if !ok {
				flush()
				return
			}
			batch = append(batch, r)
			if len(batch) >= sinkBatch {
				flush()
			}
		case <-t.C:
			flush()
		}
	}
}

func (s *Sink) ship(batch []Row) {
	if s.url == "" {
		s.mu.Lock()
		for _, r := range batch {
			if len(s.ring) < sinkRing {
				s.ring = append(s.ring, r)
			} else {
				s.ring[s.pos] = r
				s.pos = (s.pos + 1) % sinkRing
			}
		}
		s.mu.Unlock()
		s.shipped.Add(int64(len(batch)))
		return
	}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	for i := range batch {
		if err := enc.Encode(&batch[i]); err != nil {
			s.failed.Add(1)
		}
	}
	q := url.Values{}
	q.Set("query", "INSERT INTO "+FeaturesTable+" FORMAT JSONEachRow")
	q.Set("async_insert", "1")
	q.Set("wait_for_async_insert", "0")
	ctx, cancel := context.WithTimeout(context.Background(), sinkTimout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, s.url+"/?"+q.Encode(), &buf)
	if err != nil {
		s.failed.Add(int64(len(batch)))
		slog.Warn("features: request build failed", "err", err)
		return
	}
	req.Header.Set("Content-Type", "application/x-ndjson")
	resp, err := s.client.Do(req)
	if err != nil {
		s.failed.Add(int64(len(batch)))
		slog.Warn("features: clickhouse insert failed", "err", err, "batch", len(batch))
		return
	}
	resp.Body.Close()
	if resp.StatusCode >= 300 {
		s.failed.Add(int64(len(batch)))
		slog.Warn("features: clickhouse insert rejected", "status", resp.StatusCode, "batch", len(batch))
		return
	}
	s.shipped.Add(int64(len(batch)))
}
