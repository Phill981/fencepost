package model

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

func writeModel(t *testing.T) string {
	t.Helper()
	p := filepath.Join(t.TempDir(), "model.json")
	if err := os.WriteFile(p, modelJSON(0.25, handBuilt(), nil), 0o600); err != nil {
		t.Fatal(err)
	}
	return p
}

func obs() Obs {
	return Obs{
		Site: "site_a", RID: "r1", Match: tables.MatchNone, RatePM: 2, LateRan: true,
		Result:  score.Result{Score: 62, Family: "unknown", Group: "unverified_automation", Band: "likely_automation", Evidence: []string{"ua:raw_tool", "ip:datacenter"}},
		Hdr:     [][2]string{{"accept", "*/*"}},
		Verdict: "allow", Mode: "monitor",
	}
}

func TestLoggingOffByDefault(t *testing.T) {
	for _, k := range []string{"FEATURE_LOGGING", "FEATURE_LOG_RATE", "MODEL_FILE"} {
		t.Setenv(k, "")
	}
	c := ConfigFromEnv("http://ch:8123")
	if c.Logging || c.Rate != DefaultRate || c.ModelFile != "" {
		t.Fatalf("defaults = %+v", c)
	}
	if s := New(c); s != nil {
		t.Fatal("default config must build no shadow at all (nil: zero cost on the hot path)")
	}
	var nilShadow *Shadow
	nilShadow.Observe(obs()) // must not panic
	nilShadow.Close()

	t.Setenv("FEATURE_LOGGING", "1")
	t.Setenv("FEATURE_LOG_RATE", "7") // out of range → default
	if c := ConfigFromEnv(""); !c.Logging || c.Rate != DefaultRate {
		t.Fatalf("env = %+v", c)
	}
	t.Setenv("FEATURE_LOG_RATE", "0.2")
	if c := ConfigFromEnv(""); c.Rate != 0.2 {
		t.Fatalf("rate = %v", c.Rate)
	}
}

func waitRows(t *testing.T, s *Sink, n int) []Row {
	t.Helper()
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if r := s.Recent(); len(r) >= n {
			return r
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatalf("sink has %d rows, want %d", len(s.Recent()), n)
	return nil
}

func TestObserveLogsRowWithShadowScore(t *testing.T) {
	s := New(Config{Logging: true, Rate: 1, ModelFile: writeModel(t)})
	defer s.Close()
	o := obs()
	s.Observe(o)
	rows := waitRows(t, s.Sink(), 1)
	r := rows[0]
	v := Build(&o)
	want := s.ens.Score(&v)
	if r.ShadowScore == nil || *r.ShadowScore != want || r.ModelID != "test-model" {
		t.Fatalf("shadow = %v model=%q, want %d", r.ShadowScore, r.ModelID, want)
	}
	if r.RuleScore != 62 || r.Verdict != "allow" || r.SiteID != "site_a" || r.SampleRate != 1 ||
		r.FeatureVersion != FeatureVersion || r.Features[FUARawTool] != 1 || r.Features[FRuleScore] != 62 {
		t.Fatalf("row = %+v", r)
	}
	// Columns in JSON must match 006_features.sql.
	b, _ := json.Marshal(r)
	for _, col := range []string{`"ts"`, `"site_id"`, `"request_id"`, `"feature_version"`, `"features"`,
		`"rule_score"`, `"rule_band"`, `"verdict"`, `"mode"`, `"family"`, `"family_group"`, `"evidence"`,
		`"shadow_score"`, `"model_id"`, `"sample_rate"`} {
		if !strings.Contains(string(b), col) {
			t.Errorf("row JSON lacks %s", col)
		}
	}
	if strings.Contains(string(b), `"ip"`) || strings.Contains(string(b), `"ua"`) {
		t.Error("row JSON must not carry raw ip/ua")
	}
	ev, dis, _ := s.Stats()
	if ev != 1 || dis > 1 {
		t.Errorf("stats ev=%d dis=%d", ev, dis)
	}
}

func TestObserveWithoutModelHasNullShadow(t *testing.T) {
	s := New(Config{Logging: true, Rate: 1})
	defer s.Close()
	s.Observe(obs())
	r := waitRows(t, s.Sink(), 1)[0]
	b, _ := json.Marshal(r)
	if r.ShadowScore != nil || !strings.Contains(string(b), `"shadow_score":null`) {
		t.Errorf("shadow_score = %s", b)
	}
}

func TestSamplingWeight(t *testing.T) {
	s := New(Config{Logging: true, Rate: 0.25})
	defer s.Close()
	draws := []float64{0.1, 0.3, 0.9, 0.2}
	i := 0
	s.sample = func() float64 { d := draws[i%len(draws)]; i++; return d }
	for range draws {
		s.Observe(obs())
	}
	rows := waitRows(t, s.Sink(), 2)
	if len(rows) != 2 || rows[0].SampleRate != 4 {
		t.Errorf("rows=%d weight=%v, want 2 rows weighted 4", len(rows), rows[0].SampleRate)
	}
}

func TestObserveRecoversPanics(t *testing.T) {
	s := New(Config{Logging: true, Rate: 1})
	defer s.Close()
	s.sample = func() float64 { panic("boom") }
	s.Observe(obs()) // must not propagate
	if _, _, p := s.Stats(); p != 1 {
		t.Errorf("panics = %d", p)
	}
}

func TestSinkPushNeverBlocks(t *testing.T) {
	release := make(chan struct{})
	var hits atomic.Int64
	ch := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		hits.Add(1)
		<-release // a ClickHouse that hangs
	}))
	defer ch.Close()
	s := NewSink(ch.URL)
	start := time.Now()
	const n = 50000
	for i := 0; i < n; i++ {
		s.Push(Row{RequestID: "x"})
	}
	if el := time.Since(start); el > time.Second {
		t.Errorf("pushing %d rows into a stuck sink took %v", n, el)
	}
	pushed, dropped, _, _ := s.Stats()
	if dropped == 0 || pushed+dropped != n {
		t.Errorf("pushed=%d dropped=%d, want overflow dropped", pushed, dropped)
	}
	close(release)
	s.Close()
	if hits.Load() == 0 {
		t.Error("sink never tried to ship")
	}
}

func TestSinkShipsJSONEachRow(t *testing.T) {
	got := make(chan string, 4)
	ch := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		b := make([]byte, 1<<16)
		n, _ := r.Body.Read(b)
		got <- r.URL.Query().Get("query") + "\n" + string(b[:n])
	}))
	defer ch.Close()
	s := NewSink(ch.URL)
	s.Push(Row{RequestID: "r-42", Evidence: []string{}})
	s.Close()
	body := <-got
	if !strings.HasPrefix(body, "INSERT INTO features FORMAT JSONEachRow\n") || !strings.Contains(body, `"request_id":"r-42"`) {
		t.Errorf("body = %q", body)
	}
}

// BenchmarkObserveUnsampled is what ~99 % of requests cost at the default
// rate with a model loaded: vector + ensemble, no row.
func BenchmarkObserveUnsampled(b *testing.B) {
	e := randomEnsemble(b, 200, 6)
	s := &Shadow{ens: e, logging: true, rate: 0, sample: func() float64 { return 1 }}
	o := obs()
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		s.Observe(o)
	}
}
