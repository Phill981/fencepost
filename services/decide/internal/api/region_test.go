package api

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// regionServer is a decide wired to a fake control plane that knows one eu
// key and one us key, with one memory-ring sink per configured region.
func regionServer(t *testing.T, leaves map[string]*events.Sink) (*httptest.Server, *Server) {
	t.Helper()
	control := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Header.Get("X-Fencepost-Key") {
		case "fp_live_eu":
			w.Write([]byte(`{"site_id":"site_eu","plan":"growth","status":"active","region":"eu"}`))
		case "fp_live_us":
			w.Write([]byte(`{"site_id":"site_us","plan":"growth","status":"active","region":"us"}`))
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	t.Cleanup(control.Close)
	store, err := tables.Load("", "")
	if err != nil {
		t.Fatal(err)
	}
	sink := events.NewRegionRouter(leaves)
	t.Cleanup(sink.Close)
	s := &Server{
		JWTSecret: []byte("test-secret"),
		Tables:    store,
		Policies:  policy.NewProvider("", ""),
		Keys:      license.NewKeyValidator(control.URL, ""),
		Limiter:   ratelimit.NewMemory(),
		Sink:      sink,
		Meter:     events.NewMeter(nil),
	}
	ts := httptest.NewServer(s.Router())
	t.Cleanup(ts.Close)
	return ts, s
}

func postEvents(t *testing.T, ts *httptest.Server, jwt, rid string) {
	t.Helper()
	body := `{"events":[{"rid":"` + rid + `","ts":1760522400000,"ip":"198.51.100.7","ua":"Mozilla/5.0",` +
		`"path":"/a","method":"GET","verdict":"allow","mode":"monitor","source":"api"}]}`
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/v1/events", bytes.NewBufferString(body))
	req.Header.Set("Authorization", "Bearer "+jwt)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusAccepted {
		t.Fatalf("events: %d", resp.StatusCode)
	}
}

func ringIDs(s *events.Sink) string {
	var ids []string
	for _, raw := range s.Recent() {
		var m map[string]any
		if json.Unmarshal(raw, &m) == nil {
			ids = append(ids, m["site_id"].(string)+"/"+m["request_id"].(string))
		}
	}
	return strings.Join(ids, ",")
}

func waitRing(t *testing.T, s *events.Sink, want string) {
	t.Helper()
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if ringIDs(s) == want {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatalf("ring = %q, want %q", ringIDs(s), want)
}

func TestLicenseCarriesSiteRegion(t *testing.T) {
	ts, s := regionServer(t, map[string]*events.Sink{"eu": events.NewSink("")})
	jwt, code := getLicense(t, ts, "fp_live_us")
	if code != 0 && code != http.StatusOK {
		t.Fatalf("license: %d", code)
	}
	c, err := license.Validate(s.JWTSecret, jwt)
	if err != nil || c.Site != "site_us" || c.DataRegion() != "us" {
		t.Fatalf("claims = %+v, %v", c, err)
	}
}

func TestEventsRoutedByLicenseRegion(t *testing.T) {
	eu, us := events.NewSink(""), events.NewSink("")
	ts, _ := regionServer(t, map[string]*events.Sink{"eu": eu, "us": us})
	euJWT, _ := getLicense(t, ts, "fp_live_eu")
	usJWT, _ := getLicense(t, ts, "fp_live_us")

	postEvents(t, ts, usJWT, "U1")
	postEvents(t, ts, euJWT, "E1")

	waitRing(t, us, "site_us/U1")
	waitRing(t, eu, "site_eu/E1")
}

func TestEventsOfUnconfiguredRegionAreDroppedNotRedirected(t *testing.T) {
	eu := events.NewSink("")
	ts, s := regionServer(t, map[string]*events.Sink{"eu": eu}) // no us sink
	usJWT, _ := getLicense(t, ts, "fp_live_us")
	euJWT, _ := getLicense(t, ts, "fp_live_eu")

	postEvents(t, ts, usJWT, "U1")
	postEvents(t, ts, euJWT, "E1")

	waitRing(t, eu, "site_eu/E1") // the us row never shows up here
	if d := s.Sink.RegionDropped()["us"]; d != 1 {
		t.Fatalf("us drops = %d, want 1", d)
	}
}

func TestLedgerRoutedByLicenseRegion(t *testing.T) {
	eu, us := events.NewTableSink("", events.LedgerTable), events.NewTableSink("", events.LedgerTable)
	ts, s := regionServer(t, map[string]*events.Sink{"eu": events.NewSink("")})
	s.Ledger = events.NewRegionRouter(map[string]*events.Sink{"eu": eu, "us": us})
	t.Cleanup(s.Ledger.Close)
	s.Policies.Seed("site_us", payPolicy("enforce"), time.Minute)
	usJWT, _ := getLicense(t, ts, "fp_live_us")
	if out, code := postDecide(t, ts, usJWT, gptbot("/premium/a")); code != http.StatusOK || out.Charge == nil {
		t.Fatalf("decide: %d %+v", code, out)
	}
	deadline := time.Now().Add(3 * time.Second)
	for len(us.Recent()) == 0 && time.Now().Before(deadline) {
		time.Sleep(20 * time.Millisecond)
	}
	if len(us.Recent()) != 1 || len(eu.Recent()) != 0 {
		t.Fatalf("ledger rows: us=%d eu=%d", len(us.Recent()), len(eu.Recent()))
	}
}

func TestReputationReadOnlyFromOwnRegion(t *testing.T) {
	body := map[string]any{
		"site": "x", "ip": "84.112.33.11", "method": "GET", "path": "/blog/x",
		"ua":  "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		"hdr": [][]string{{"accept", "text/html"}, {"accept-language", "de-AT"}},
	}
	ts, s := regionServer(t, map[string]*events.Sink{"eu": events.NewSink("")})
	usJWT, _ := getLicense(t, ts, "fp_live_us")
	euJWT, _ := getLicense(t, ts, "fp_live_eu")
	baseline, _ := postDecide(t, ts, usJWT, body)

	// Only the legacy single client (= eu store): a us site must not read it.
	s.Reputation = reputation.New(fakeRepKV{value: "90"})
	usOnEU, _ := postDecide(t, ts, usJWT, body)
	if usOnEU.Score != baseline.Score {
		t.Fatalf("us site read the eu reputation store: %d vs %d", usOnEU.Score, baseline.Score)
	}
	euOnEU, _ := postDecide(t, ts, euJWT, body)
	if euOnEU.Score <= baseline.Score {
		t.Fatalf("eu site lost its reputation layer: %d", euOnEU.Score)
	}

	// Per-region stores: each region reads its own.
	s.Reputations = map[string]*reputation.Client{"us": reputation.New(fakeRepKV{value: "90"})}
	usOwn, _ := postDecide(t, ts, usJWT, body)
	euNone, _ := postDecide(t, ts, euJWT, body)
	if usOwn.Score <= baseline.Score || euNone.Score != baseline.Score {
		t.Fatalf("per-region reputation: us=%d eu=%d baseline=%d", usOwn.Score, euNone.Score, baseline.Score)
	}
}
