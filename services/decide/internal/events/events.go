// Package events accepts fire-and-forget request-event batches
// (POST /v1/events) and forwards them to ClickHouse when CLICKHOUSE_URL is
// set, otherwise it keeps a bounded in-memory ring and logs counts. Pushing
// never blocks the caller: when the queue is full, events are dropped.
//
// Each sink stores for one data region; NewRegionRouter routes batches to the
// sink of the site's region and drops (never redirects) rows of a region that
// has no sink. See region.go.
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

	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/trace"

	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"
)

// Sink buffers events and ships them asynchronously.
type Sink struct {
	ch            chan json.RawMessage
	clickhouseURL string
	client        *http.Client
	sink          string // clickhouse | kafka | both
	kafka         *kafkaWriter
	table         string // ClickHouse table the rows go to (default "events")

	// Data residency (region.go). region is the data region a single-region
	// sink stores for ("" = license.DefaultRegion). regions is non-nil only
	// on a router, which ships nothing itself and has no worker.
	region  string
	regions map[string]*Sink
	drops   regionDrops

	mu      sync.Mutex
	ring    []json.RawMessage
	ringPos int
	total   int64
	dropped int64

	done chan struct{}

	// Reputation evidence (evidence.go): decide-authored, Kafka only.
	evid      chan Evidence
	evDone    chan struct{}
	evRing    []Evidence
	evDropped int64
}

const (
	queueSize  = 8192
	ringSize   = 1024
	batchMax   = 500
	flushEvery = time.Second
)

// NewSink builds a ClickHouse-destined sink. Empty clickhouseURL means
// memory-ring mode.
func NewSink(clickhouseURL string) *Sink {
	return NewSinkWith(clickhouseURL, SinkClickHouse, nil, "")
}

// NewSinkWith builds a sink for the chosen destination. For kafka/both,
// brokers and topic must be set; a kafka destination skips the direct
// ClickHouse insert because the scorer owns it downstream.
func NewSinkWith(clickhouseURL, sink string, brokers []string, topic string) *Sink {
	s := &Sink{
		ch:            make(chan json.RawMessage, queueSize),
		clickhouseURL: strings.TrimRight(clickhouseURL, "/"),
		client:        &http.Client{Timeout: 10 * time.Second},
		sink:          ParseSink(sink),
		ring:          make([]json.RawMessage, ringSize),
		done:          make(chan struct{}),
		table:         "events",
		evid:          make(chan Evidence, queueSize),
		evDone:        make(chan struct{}),
	}
	if s.sink != SinkClickHouse && len(brokers) > 0 {
		if topic == "" {
			topic = "fencepost.events"
		}
		s.kafka = newKafkaWriter(brokers, topic)
	}
	go s.run()
	go s.runEvidence()
	return s
}

// LedgerTable is the ClickHouse table pay-per-crawl ledger rows go to
// (infra/clickhouse/004_crawl_ledger.sql).
const LedgerTable = "crawl_ledger"

// NewTableSink builds a sink that inserts straight into a given ClickHouse
// table (never Kafka: the scorer only understands request events). Empty
// clickhouseURL means memory-ring mode, exactly like NewSink.
func NewTableSink(clickhouseURL, table string) *Sink {
	s := NewSinkWith(clickhouseURL, SinkClickHouse, nil, "")
	if table != "" {
		s.table = table
	}
	return s
}

// Push enqueues events of a default-region site without ever blocking;
// overflow is dropped. Callers that know the site's region use PushRegion.
func (s *Sink) Push(evts []json.RawMessage) {
	s.PushRegion(license.DefaultRegion, evts)
}

// enqueue puts rows on this leaf sink's queue; overflow is dropped.
func (s *Sink) enqueue(evts []json.RawMessage) {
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

// Recent returns the rows held in the memory ring (memory-ring mode only),
// oldest first; on a router, every leaf's rows in region order. For tests and
// debugging; never on the request path.
func (s *Sink) Recent() []json.RawMessage {
	if s.regions != nil {
		var out []json.RawMessage
		for _, r := range s.Regions() {
			out = append(out, s.regions[r].Recent()...)
		}
		return out
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]json.RawMessage, 0, ringSize)
	for i := 0; i < ringSize; i++ {
		if e := s.ring[(s.ringPos+i)%ringSize]; e != nil {
			out = append(out, e)
		}
	}
	return out
}

// Close drains what it can and stops the worker (on a router: every leaf).
func (s *Sink) Close() {
	if s.regions != nil {
		for _, leaf := range s.regions {
			leaf.Close()
		}
		return
	}
	close(s.ch)
	<-s.done
	close(s.evid)
	<-s.evDone
	if s.kafka != nil {
		s.kafka.Close()
	}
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
	var span trace.Span
	if t := telemetry.Tracer(); t != nil {
		_, span = t.Start(context.Background(), "events.ship")
		defer span.End()
		dest := s.sink
		if s.kafka == nil {
			dest = SinkClickHouse
		}
		if s.clickhouseURL == "" && dest == SinkClickHouse {
			dest = "memory"
		}
		span.SetAttributes(attribute.Int("batch.size", len(batch)),
			attribute.String("sink", dest), attribute.String("table", s.table),
			attribute.String("region", s.DataRegion()))
	}
	fail := func(msg string) {
		if span != nil {
			span.SetStatus(codes.Error, msg)
		}
	}
	if s.kafka != nil {
		s.kafka.publish(batch)
		if s.sink == SinkKafka {
			// The scorer inserts these rows; nothing else to do here.
			s.mu.Lock()
			s.total += int64(len(batch))
			s.mu.Unlock()
			return
		}
	}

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

	status, err := s.insert(batch)
	if err == nil && status >= 400 && status < 500 && s.table == "events" {
		// Rows are normalised to the column set, so a rejected batch should
		// not happen; if one does, no tenant's rows may sink another's:
		// retry once per site, so only the offending site's rows are lost.
		if groups := bySite(batch); len(groups) > 1 {
			slog.Warn("events: clickhouse rejected a mixed batch, retrying per site", "status", status, "sites", len(groups))
			failed := 0
			for _, g := range groups {
				if st, e := s.insert(g); e != nil || st >= 300 {
					failed += len(g)
				}
			}
			if failed > 0 {
				slog.Warn("events: rows rejected after the per-site retry", "rows", failed, "batch", len(batch))
				fail("clickhouse insert rejected")
			}
			return
		}
	}
	if err != nil {
		slog.Warn("events: clickhouse insert failed", "err", err, "batch", len(batch))
		fail("clickhouse insert failed")
		return
	}
	if status >= 300 {
		slog.Warn("events: clickhouse insert rejected", "status", status, "batch", len(batch))
		fail("clickhouse insert rejected")
		return
	}
	slog.Debug("events: shipped to clickhouse", "batch", len(batch), "total", total)
}

// insert posts one JSONEachRow INSERT and returns the HTTP status.
func (s *Sink) insert(batch []json.RawMessage) (int, error) {
	var buf bytes.Buffer
	for _, e := range batch {
		buf.Write(e)
		buf.WriteByte('\n')
	}
	q := url.Values{}
	q.Set("query", "INSERT INTO "+s.table+" FORMAT JSONEachRow")
	if s.table == LedgerTable {
		// Ledger rows gain columns over time (007 added receipt_id, signed,
		// currency); a ClickHouse that has not applied the newest migration
		// yet stores the known columns instead of rejecting the whole batch.
		q.Set("input_format_skip_unknown_fields", "1")
	}
	q.Set("async_insert", "1")
	q.Set("wait_for_async_insert", "0")
	u := s.clickhouseURL + "/?" + q.Encode()

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, u, &buf)
	if err != nil {
		return 0, err
	}
	req.Header.Set("Content-Type", "application/x-ndjson")
	resp, err := s.client.Do(req)
	if err != nil {
		return 0, err
	}
	resp.Body.Close()
	return resp.StatusCode, nil
}

// bySite groups rows by their site_id (rows are normalised Row JSON).
func bySite(batch []json.RawMessage) [][]json.RawMessage {
	idx := map[string]int{}
	var out [][]json.RawMessage
	for _, e := range batch {
		var r struct {
			SiteID string `json:"site_id"`
		}
		_ = json.Unmarshal(e, &r)
		i, ok := idx[r.SiteID]
		if !ok {
			i = len(out)
			idx[r.SiteID] = i
			out = append(out, nil)
		}
		out[i] = append(out[i], e)
	}
	return out
}
