package events

import (
	"bufio"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

// fakeClickHouse records every row inserted into it, per table.
type fakeClickHouse struct {
	srv  *httptest.Server
	mu   sync.Mutex
	rows map[string][]string // table -> rows
	skip map[string]string   // table -> input_format_skip_unknown_fields
}

func newFakeClickHouse(t *testing.T) *fakeClickHouse {
	t.Helper()
	f := &fakeClickHouse{rows: map[string][]string{}, skip: map[string]string{}}
	f.srv = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		q := r.URL.Query().Get("query") // INSERT INTO <table> FORMAT JSONEachRow
		fields := strings.Fields(q)
		table := ""
		if len(fields) >= 3 {
			table = fields[2]
		}
		body, _ := io.ReadAll(r.Body)
		sc := bufio.NewScanner(strings.NewReader(string(body)))
		f.mu.Lock()
		f.skip[table] = r.URL.Query().Get("input_format_skip_unknown_fields")
		for sc.Scan() {
			if line := strings.TrimSpace(sc.Text()); line != "" {
				f.rows[table] = append(f.rows[table], line)
			}
		}
		f.mu.Unlock()
	}))
	t.Cleanup(f.srv.Close)
	return f
}

func (f *fakeClickHouse) count(table string) int {
	f.mu.Lock()
	defer f.mu.Unlock()
	return len(f.rows[table])
}

func (f *fakeClickHouse) all(table string) []string {
	f.mu.Lock()
	defer f.mu.Unlock()
	return append([]string(nil), f.rows[table]...)
}

func waitFor(t *testing.T, cond func() bool) {
	t.Helper()
	deadline := time.Now().Add(4 * time.Second)
	for time.Now().Before(deadline) {
		if cond() {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatal("condition not reached in time")
}

func rows(ids ...string) []json.RawMessage {
	out := make([]json.RawMessage, 0, len(ids))
	for _, id := range ids {
		out = append(out, json.RawMessage(`{"request_id":"`+id+`"}`))
	}
	return out
}

func TestRouterWritesEachRegionOnlyToItsOwnStore(t *testing.T) {
	eu, us := newFakeClickHouse(t), newFakeClickHouse(t)
	r := NewRegionRouter(map[string]*Sink{"eu": NewSink(eu.srv.URL), "us": NewSink(us.srv.URL)})

	r.PushRegion("us", rows("us1", "us2"))
	r.PushRegion("eu", rows("eu1"))
	r.PushRegion("", rows("eu2")) // no region claim = default region
	r.Push(rows("eu3"))           // legacy callers = default region
	r.Close()                     // drains

	if got := us.all("events"); len(got) != 2 || !strings.Contains(strings.Join(got, ""), "us1") {
		t.Fatalf("us store rows = %v, want us1+us2", got)
	}
	for _, row := range eu.all("events") {
		if strings.Contains(row, `"us`) {
			t.Fatalf("a us row reached the eu store: %s", row)
		}
	}
	if eu.count("events") != 3 {
		t.Fatalf("eu store rows = %v, want 3", eu.all("events"))
	}
}

func TestRouterDropsAndCountsRegionWithoutSink(t *testing.T) {
	eu := newFakeClickHouse(t)
	r := NewRegionRouter(map[string]*Sink{"eu": NewSink(eu.srv.URL)})

	r.PushRegion("us", rows("a", "b", "c"))
	r.PushRegion("apac", rows("d"))
	r.PushRegion("eu", rows("e"))
	r.Close()

	if eu.count("events") != 1 {
		t.Fatalf("eu store got %v: unconfigured regions must never fall back to it", eu.all("events"))
	}
	d := r.RegionDropped()
	if d["us"] != 3 || d["apac"] != 1 || d["eu"] != 0 {
		t.Fatalf("dropped = %v, want us:3 apac:1", d)
	}
}

// A plain (pre-region) sink is the default region's store: it keeps taking
// eu rows exactly as before and refuses rows of any other region.
func TestSingleSinkIsDefaultRegionOnly(t *testing.T) {
	eu := newFakeClickHouse(t)
	s := NewSink(eu.srv.URL)
	if s.DataRegion() != "eu" || s.Region("eu") != s || s.Region("us") != nil {
		t.Fatal("a plain sink must be an eu sink")
	}
	s.Push(rows("legacy"))
	s.PushRegion("us", rows("x"))
	s.Close()
	if eu.count("events") != 1 {
		t.Fatalf("rows = %v, want only the eu row", eu.all("events"))
	}
	if s.RegionDropped()["us"] != 1 {
		t.Fatalf("dropped = %v", s.RegionDropped())
	}
}

func TestRegionConfigsBackwardsCompatibleSingleURL(t *testing.T) {
	env := map[string]string{"CLICKHOUSE_URL": "http://ch:8123", "KAFKA_BROKERS": "rp:9092"}
	cfgs := RegionConfigsFromEnv(func(k string) string { return env[k] })
	if len(cfgs) != 1 {
		t.Fatalf("configs = %+v, want only eu (us is opt-in)", cfgs)
	}
	c := cfgs[0]
	if c.Region != "eu" || c.ClickHouseURL != "http://ch:8123" || c.Sink != SinkClickHouse ||
		c.Topic != "fencepost.events" {
		t.Fatalf("eu config = %+v", c)
	}
	// Nothing at all: eu still exists (memory ring), as before.
	if cfgs := RegionConfigsFromEnv(func(string) string { return "" }); len(cfgs) != 1 || cfgs[0].Region != "eu" {
		t.Fatalf("empty env configs = %+v", cfgs)
	}
}

func TestRegionConfigsPerRegion(t *testing.T) {
	env := map[string]string{
		"CLICKHOUSE_URL":    "http://legacy:8123",
		"CLICKHOUSE_URL_EU": "http://ch-eu:8123",
		"CLICKHOUSE_URL_US": "http://ch-us:8123",
		"EVENTS_SINK":       "kafka",
		"KAFKA_BROKERS":     "rp:9092",
		"KAFKA_TOPIC":       "fencepost.events",
		"KAFKA_TOPIC_US":    "fencepost.events.us",
	}
	cfgs := RegionConfigsFromEnv(func(k string) string { return env[k] })
	if len(cfgs) != 2 {
		t.Fatalf("configs = %+v", cfgs)
	}
	eu, us := cfgs[0], cfgs[1]
	if eu.ClickHouseURL != "http://ch-eu:8123" || eu.Topic != "fencepost.events" || eu.Sink != SinkKafka {
		t.Fatalf("eu = %+v", eu)
	}
	if us.ClickHouseURL != "http://ch-us:8123" || us.Topic != "fencepost.events.us" ||
		len(us.Brokers) != 1 || us.Sink != SinkKafka {
		t.Fatalf("us = %+v", us)
	}
}

// The us region never inherits the eu topic or the legacy single URL: an
// unconfigured us has no sink at all (its rows are dropped, not mixed in).
func TestRegionConfigsUSNeverInheritsEU(t *testing.T) {
	env := map[string]string{
		"CLICKHOUSE_URL": "http://ch:8123", "EVENTS_SINK": "both",
		"KAFKA_BROKERS": "rp:9092", "KAFKA_TOPIC": "fencepost.events",
	}
	for _, c := range RegionConfigsFromEnv(func(k string) string { return env[k] }) {
		if c.Region == "us" {
			t.Fatalf("us configured from eu variables: %+v", c)
		}
	}
	// Kafka-only us: forced to the kafka destination, never the memory ring.
	env["KAFKA_TOPIC_US"] = "fencepost.events.us"
	env["EVENTS_SINK"] = "clickhouse"
	cfgs := RegionConfigsFromEnv(func(k string) string { return env[k] })
	if len(cfgs) != 2 || cfgs[1].Sink != SinkKafka || cfgs[1].ClickHouseURL != "" {
		t.Fatalf("kafka-only us = %+v", cfgs)
	}
}

func TestNewRegionalSinksRoutesEventsAndLedger(t *testing.T) {
	eu, us := newFakeClickHouse(t), newFakeClickHouse(t)
	evts, ledger := NewRegionalSinks([]RegionConfig{
		{Region: "eu", ClickHouseURL: eu.srv.URL, Sink: SinkClickHouse},
		{Region: "us", ClickHouseURL: us.srv.URL, Sink: SinkClickHouse},
	})
	evts.PushRegion("us", rows("e-us"))
	ledger.PushRegion("us", rows("l-us"))
	ledger.PushRegion("eu", rows("l-eu"))
	evts.Close()
	ledger.Close()
	if us.count("events") != 1 || us.count(LedgerTable) != 1 {
		t.Fatalf("us store = %v", us.rows)
	}
	if eu.count("events") != 0 || eu.count(LedgerTable) != 1 {
		t.Fatalf("eu store = %v", eu.rows)
	}
}

func TestLedgerWithoutRegionClickHouseDrops(t *testing.T) {
	eu := newFakeClickHouse(t)
	// us publishes events to Kafka only: no ClickHouse URL → no ledger sink.
	evts, ledger := NewRegionalSinks([]RegionConfig{
		{Region: "eu", ClickHouseURL: eu.srv.URL, Sink: SinkClickHouse},
		{Region: "us", Sink: SinkKafka, Brokers: []string{"127.0.0.1:1"}, Topic: "fencepost.events.us"},
	})
	defer evts.Close()
	ledger.PushRegion("us", rows("l-us"))
	ledger.Close()
	if eu.count(LedgerTable) != 0 {
		t.Fatal("us ledger row reached the eu store")
	}
	if ledger.RegionDropped()["us"] != 1 {
		t.Fatalf("ledger drops = %v", ledger.RegionDropped())
	}
}

func TestRouterRoutesKafkaPerRegionTopic(t *testing.T) {
	euRec, usRec := &recorder{}, &recorder{}
	euSink := NewSinkWith("", SinkKafka, []string{"127.0.0.1:1"}, "fencepost.events")
	usSink := NewSinkWith("", SinkKafka, []string{"127.0.0.1:1"}, "fencepost.events.us")
	euSink.kafka.w, usSink.kafka.w = euRec, usRec // before any push: happens-before via the queue
	r := NewRegionRouter(map[string]*Sink{"eu": euSink, "us": usSink})
	r.PushRegion("us", rows("u1", "u2"))
	r.PushRegion("eu", rows("e1"))
	waitFor(t, func() bool { return usRec.count() == 2 && euRec.count() == 1 })
	r.Close()
	for _, m := range euRec.msgs {
		if strings.Contains(string(m.Value), `"u`) {
			t.Fatalf("us row published to the eu topic: %s", m.Value)
		}
	}
}

func TestLedgerInsertsToleratePendingColumns(t *testing.T) {
	ch := newFakeClickHouse(t)
	ledger, evs := NewTableSink(ch.srv.URL, LedgerTable), NewSink(ch.srv.URL)
	t.Cleanup(ledger.Close)
	t.Cleanup(evs.Close)
	ledger.Push(rows("l1"))
	evs.Push(rows("e1"))
	waitFor(t, func() bool { return ch.count(LedgerTable) == 1 && ch.count("events") == 1 })
	ch.mu.Lock()
	defer ch.mu.Unlock()
	if ch.skip[LedgerTable] != "1" || ch.skip["events"] != "" {
		t.Errorf("skip_unknown_fields = %v, want only the ledger insert to set it", ch.skip)
	}
}
