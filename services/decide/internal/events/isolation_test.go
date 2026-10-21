package events

import (
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

// Regression (injection audit item 1b): if ClickHouse rejects a batch, one
// tenant's rows must not take the other tenants' rows down with them.
func TestRejectedBatchIsRetriedPerSite(t *testing.T) {
	var mu sync.Mutex
	var stored []string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		if strings.Contains(string(body), `"site_id":"site_bad"`) {
			http.Error(w, "Cannot parse input", http.StatusBadRequest)
			return
		}
		mu.Lock()
		for _, l := range strings.Split(strings.TrimSpace(string(body)), "\n") {
			stored = append(stored, l)
		}
		mu.Unlock()
	}))
	t.Cleanup(srv.Close)
	s := NewSink(srv.URL)
	t.Cleanup(s.Close)
	var batch []json.RawMessage
	for _, site := range []string{"site_a", "site_bad", "site_b", "site_a"} {
		row, _ := Normalize(json.RawMessage(`{"request_id":"r"}`), site)
		batch = append(batch, row)
	}
	s.Push(batch)
	deadline := time.Now().Add(4 * time.Second)
	for time.Now().Before(deadline) {
		mu.Lock()
		n := len(stored)
		mu.Unlock()
		if n == 3 {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	mu.Lock()
	defer mu.Unlock()
	t.Fatalf("stored %d rows, want the 3 rows of the two good sites: %v", len(stored), stored)
}

// The H1 trust boundary on the wire: only decide's evidence carries the
// fp-kind header; a row posted to /v1/events never does, whatever it says.
func TestEvidenceIsTheOnlyHeaderedMessage(t *testing.T) {
	rec := &recorder{}
	s := NewSinkWith("", SinkKafka, []string{"127.0.0.1:1"}, "t")
	s.kafka.w = rec
	row, _ := Normalize(json.RawMessage(`{"rid":"r","ip":"203.0.113.9","score":100,"verdict":"block",`+
		`"sample_rate":1000,"fp-kind":"evidence","bad":1,"hard":1}`), "site_evil")
	s.Push([]json.RawMessage{row})
	s.PushEvidence("eu", Evidence{TS: "2026-10-15 10:00:00.000", SiteID: "site_a", IPPrefix: "203.0.113.0/24", Bad: 1})
	waitFor(t, func() bool { return rec.count() == 2 })
	s.Close()
	headered := 0
	for _, m := range rec.msgs {
		if len(m.Headers) == 1 && m.Headers[0].Key == EvidenceHeader && string(m.Headers[0].Value) == EvidenceKind {
			headered++
			if !strings.Contains(string(m.Value), `"site_id":"site_a"`) {
				t.Errorf("headered message is not the evidence: %s", m.Value)
			}
		} else if len(m.Headers) != 0 {
			t.Errorf("unexpected headers %v", m.Headers)
		}
	}
	if headered != 1 {
		t.Errorf("headered messages = %d, want 1 (the evidence only)", headered)
	}
}
