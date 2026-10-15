package api

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/model"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// extremeModel writes a one-leaf model that scores every request 100 (or 0
// when low): the most opinionated shadow model possible. If any of it leaked
// into the decision, the responses would differ.
func extremeModel(t testing.TB, low bool) string {
	t.Helper()
	v := 50.0
	if low {
		v = -50
	}
	m := map[string]any{
		"format": model.FormatName, "format_version": model.FormatVersion,
		"feature_version": model.FeatureVersion, "feature_names": model.Names, "base_score": 0,
		"trees": []map[string]any{{
			"feature": []int{0}, "threshold": []float64{0}, "left": []int{-1}, "right": []int{-1}, "value": []float64{v},
		}},
		"meta": map[string]any{"model_id": "extreme", "synthetic": true},
	}
	b, _ := json.Marshal(m)
	p := filepath.Join(t.TempDir(), "model.json")
	if err := os.WriteFile(p, b, 0o600); err != nil {
		t.Fatal(err)
	}
	return p
}

func shadowTestServer(t testing.TB, shadow *model.Shadow) http.Handler {
	t.Helper()
	store, err := tables.Load("", "")
	if err != nil {
		t.Fatal(err)
	}
	sink := events.NewSink("")
	t.Cleanup(sink.Close)
	s := &Server{
		JWTSecret: []byte("test-secret"),
		Tables:    store,
		Policies:  policy.NewProvider("", ""),
		Keys:      license.NewKeyValidator("", ""),
		Limiter:   ratelimit.NewMemory(),
		Sink:      sink,
		Meter:     events.NewMeter(nil),
		Behaviour: behaviour.NewMemory(),
		JA4:       ja4.NewMemory(),
		Shadow:    shadow,
	}
	return s.Router()
}

// decideBodies covers every identity path plus the late layers.
func decideBodies() [][]byte {
	chrome := "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
	reqs := []map[string]any{
		{"ip": "73.63.1.2", "ua": chrome, "path": "/", "hdr": [][2]string{{"accept", "text/html"}, {"accept-language", "en"}, {"referer", "https://x.example/"}}, "ja4": "t13d1516h2_aaaa_bbbb"},
		{"ip": "52.3.4.5", "ua": "python-requests/2.32.3", "path": "/api/x", "hdr": [][2]string{{"accept", "*/*"}}, "ja4": "t13d201000_rawtool0_00000000"},
		{"ip": "95.216.3.4", "ua": "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.2; +https://openai.com/gptbot", "path": "/blog/post-1"},
		{"ip": "66.249.66.1", "ua": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", "path": "/"},
		{"ip": "110.249.1.2", "ua": "Mozilla/5.0 (compatible; Bytespider; spider-feedback@bytedance.com)", "path": "/docs"},
		{"ip": "185.220.101.42", "ua": chrome, "path": "/pricing?ref=1", "hdr": [][2]string{{"accept", "*/*"}}, "ja4": "t13d1715h2_5b57614c22b0_3d5424432f57"},
		{"ip": "not-an-ip", "ua": "", "path": ""},
		{"ip": "167.99.1.1", "ua": "curl/8.7.1", "path": "/api/public/export", "tok": "garbage"},
	}
	var out [][]byte
	for round := 0; round < 4; round++ {
		for i, r := range reqs {
			r["site"], r["rid"], r["method"] = "site_dev", fmt.Sprintf("r-%d-%d", round, i), "GET"
			b, _ := json.Marshal(r)
			out = append(out, b)
		}
	}
	return out
}

func serve(t testing.TB, h http.Handler, jwt string, body []byte) []byte {
	req := httptest.NewRequest(http.MethodPost, "/v1/decide", bytes.NewReader(body))
	req.Header.Set("Authorization", "Bearer "+jwt)
	w := httptest.NewRecorder()
	h.ServeHTTP(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("status %d: %s", w.Code, w.Body)
	}
	return w.Body.Bytes()
}

// TestShadowNeverAltersVerdict: decide responses are byte-identical with no
// shadow, with feature logging only, and with a maximally opinionated shadow
// model (always 100, always 0) at a 100 % logging rate.
func TestShadowNeverAltersVerdict(t *testing.T) {
	hi := model.New(model.Config{Logging: true, Rate: 1, ModelFile: extremeModel(t, false)})
	lo := model.New(model.Config{ModelFile: extremeModel(t, true)}) // model only, logging off
	logOnly := model.New(model.Config{Logging: true, Rate: 1})
	t.Cleanup(func() { hi.Close(); lo.Close(); logOnly.Close() })

	servers := map[string]http.Handler{
		"none": shadowTestServer(t, nil), "model=100": shadowTestServer(t, hi),
		"model=0": shadowTestServer(t, lo), "logging-only": shadowTestServer(t, logOnly),
	}
	order := []string{"none", "model=100", "model=0", "logging-only"}
	store, _ := tables.Load("", "")
	jwt, err := license.Issue([]byte("test-secret"), "site_dev", "growth", store.Current().Version, time.Now())
	if err != nil {
		t.Fatal(err)
	}
	bodies := decideBodies()
	for i, b := range bodies {
		// Interleaved so per-IP counters see the same sequence on every server.
		var ref []byte
		for _, name := range order {
			got := serve(t, servers[name], jwt, b)
			if ref == nil {
				ref = got
				continue
			}
			if !bytes.Equal(ref, got) {
				t.Fatalf("request %d: %s response differs\n none: %s\n %s: %s", i, name, ref, name, got)
			}
		}
		if bytes.Contains(ref, []byte("shadow")) {
			t.Fatalf("response mentions shadow: %s", ref)
		}
	}
	// The shadow really ran: rows with shadow_score next to the rule score.
	if ev, _, panics := hi.Stats(); ev != int64(len(bodies)) || panics != 0 {
		t.Errorf("hi evaluated %d (want %d), panics %d", ev, len(bodies), panics)
	}
	deadline := time.Now().Add(3 * time.Second)
	for (len(hi.Sink().Recent()) < len(bodies) || len(logOnly.Sink().Recent()) == 0) &&
		time.Now().Before(deadline) {
		time.Sleep(20 * time.Millisecond)
	}
	rows := hi.Sink().Recent()
	if len(rows) != len(bodies) {
		t.Fatalf("rows = %d, want %d", len(rows), len(bodies))
	}
	for _, r := range rows {
		if r.ShadowScore == nil || *r.ShadowScore != 100 || r.ModelID != "extreme" {
			t.Errorf("row %s: shadow=%v model=%q", r.RequestID, r.ShadowScore, r.ModelID)
		}
	}
	if logRows := logOnly.Sink().Recent(); len(logRows) == 0 || logRows[0].ShadowScore != nil {
		t.Errorf("logging-only rows = %d (shadow must be null)", len(logRows))
	}
}

// BenchmarkDecideShadow* are the same in-process decide benchmark as
// bench_test.go with shadow scoring configured as in production.
func benchDecideShadow(b *testing.B, shadow *model.Shadow) {
	h := shadowTestServer(b, shadow)
	store, _ := tables.Load("", "")
	jwt, _ := license.Issue([]byte("test-secret"), "site_dev", "growth", store.Current().Version, time.Now())
	body := decideBodies()[0]
	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		serve(b, h, jwt, body)
	}
}

func BenchmarkDecideShadowOff(b *testing.B) { benchDecideShadow(b, nil) }

// BENCH_MODEL_FILE=path/to/model.json benchmarks a real trained model
// (e.g. services/trainer/out/synthetic-model.json) instead of a one-leaf one.
func BenchmarkDecideShadowModelAndLogging1pct(b *testing.B) {
	path := os.Getenv("BENCH_MODEL_FILE")
	if path == "" {
		path = extremeModel(b, false)
	}
	s := model.New(model.Config{Logging: true, Rate: 0.01, ModelFile: path})
	defer s.Close()
	benchDecideShadow(b, s)
}
