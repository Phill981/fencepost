// Package events accepts fire-and-forget request-event batches
// (POST /v1/events) and forwards them to ClickHouse when CLICKHOUSE_URL is
// set, otherwise it keeps a bounded in-memory ring and logs counts. Pushing
// never blocks the caller: when the queue is full, events are dropped.
package events

import (
	"bytes"
	"context"
	"encoding/json"
	"log/slog"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"
)

// Sink buffers events and ships them asynchronously.
type Sink struct {
	ch            chan json.RawMessage
	clickhouseURL string
	client        *http.Client

	mu      sync.Mutex
	ring    []json.RawMessage
	ringPos int
	total   int64
	dropped int64

	done chan struct{}
}

const (
	queueSize  = 8192
	ringSize   = 1024
	batchMax   = 500
	flushEvery = time.Second
)

// NewSink builds a sink. Empty clickhouseURL means memory-ring mode.
func NewSink(clickhouseURL string) *Sink {
	s := &Sink{
		ch:            make(chan json.RawMessage, queueSize),
		clickhouseURL: strings.TrimRight(clickhouseURL, "/"),
		client:        &http.Client{Timeout: 10 * time.Second},
		ring:          make([]json.RawMessage, ringSize),
		done:          make(chan struct{}),
	}
	go s.run()
	return s
}

// Push enqueues events without ever blocking; overflow is dropped.
func (s *Sink) Push(evts []json.RawMessage) {
	for _, e := range evts {
		select {
		case s.ch <- e:
		default:
			s.mu.Lock()
			s.dropped++
			s.mu.Unlock()
		}
	}
}

// Close drains what it can and stops the worker.
func (s *Sink) Close() {
	close(s.ch)
	<-s.done
}

func (s *Sink) run() {
	defer close(s.done)
	ticker := time.NewTicker(flushEvery)
	defer ticker.Stop()
	batch := make([]json.RawMessage, 0, batchMax)

	flush := func() {
		if len(batch) == 0 {
			return
		}
		s.ship(batch)
		batch = batch[:0]
	}
	for {
		select {
		case e, ok := <-s.ch:
			if !ok {
				flush()
				return
			}
			batch = append(batch, e)
			if len(batch) >= batchMax {
				flush()
			}
		case <-ticker.C:
			flush()
		}
	}
}

func (s *Sink) ship(batch []json.RawMessage) {
	s.mu.Lock()
	s.total += int64(len(batch))
	total, dropped := s.total, s.dropped
	if s.clickhouseURL == "" {
		for _, e := range batch {
			s.ring[s.ringPos] = e
			s.ringPos = (s.ringPos + 1) % ringSize
		}
	}
	s.mu.Unlock()

	if s.clickhouseURL == "" {
		slog.Info("events: buffered in memory ring", "batch", len(batch), "total", total, "dropped", dropped)
		return
	}

	var buf bytes.Buffer
	for _, e := range batch {
		buf.Write(e)
		buf.WriteByte('\n')
	}
	q := url.Values{}
	q.Set("query", "INSERT INTO events FORMAT JSONEachRow")
	q.Set("async_insert", "1")
	q.Set("wait_for_async_insert", "0")
	u := s.clickhouseURL + "/?" + q.Encode()

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, u, &buf)
	if err != nil {
		slog.Warn("events: clickhouse request build failed", "err", err)
		return
	}
	req.Header.Set("Content-Type", "application/x-ndjson")
	resp, err := s.client.Do(req)
	if err != nil {
		slog.Warn("events: clickhouse insert failed", "err", err, "batch", len(batch))
		return
	}
	resp.Body.Close()
	if resp.StatusCode >= 300 {
		slog.Warn("events: clickhouse insert rejected", "status", resp.StatusCode, "batch", len(batch))
		return
	}
	slog.Debug("events: shipped to clickhouse", "batch", len(batch), "total", total)
}
