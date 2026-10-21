package api

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
)

func waitEvidence(t *testing.T, s *Server, n int) []events.Evidence {
	t.Helper()
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if ev := s.Sink.RecentEvidence(); len(ev) >= n {
			return ev
		}
		time.Sleep(20 * time.Millisecond)
	}
	return s.Sink.RecentEvidence()
}

// Regression (audit H1): reputation evidence is authored by decide from its
// own decisions; verified identities emit none; a score raised only by
// reputation does not count as bad.
func TestDecideAuthorsReputationEvidence(t *testing.T) {
	_, s := testServer(t)
	ctx := context.Background()
	s.decide(ctx, "site_a", &DecideRequest{IP: "198.51.100.7", Method: "GET", Path: "/", UA: "python-requests/2.31"})
	s.decide(ctx, "site_a", &DecideRequest{IP: "20.171.206.9", Method: "GET", Path: "/",
		UA: "Mozilla/5.0 (compatible; GPTBot/1.1; +https://openai.com/gptbot)"})
	ev := waitEvidence(t, s, 1)
	time.Sleep(1100 * time.Millisecond) // one more flush: nothing else may arrive
	ev = s.Sink.RecentEvidence()
	if len(ev) != 1 {
		t.Fatalf("evidence = %+v, want exactly the unverified request's", ev)
	}
	if ev[0].SiteID != "site_a" || ev[0].IPPrefix != "198.51.100.0/24" || ev[0].Bad != 1 {
		t.Errorf("evidence = %+v", ev[0])
	}

	// A browser-ish request pushed over 60 only by shared reputation.
	_, s2 := testServer(t)
	s2.Reputation = reputation.New(fakeRepKV{value: "90"})
	req := &DecideRequest{IP: "84.112.33.11", Method: "GET", Path: "/", JA4: chromeJA4,
		UA:  "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		Hdr: [][2]string{{"accept", "text/html"}, {"accept-language", "de-AT"}}}
	resp := s2.decide(ctx, "site_a", req)
	ev = waitEvidence(t, s2, 1)
	if len(ev) != 1 || ev[0].Bad != 0 || ev[0].JA4 != chromeJA4 {
		t.Errorf("score %d: evidence %+v, want one non-bad record (reputation must not feed itself)", resp.Score, ev)
	}
}

func postEventsRaw(t *testing.T, ts *httptest.Server, jwt string, body []byte) int {
	t.Helper()
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/v1/events", bytes.NewReader(body))
	req.Header.Set("Authorization", "Bearer "+jwt)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	return resp.StatusCode
}

// Regression (audit H1): /v1/events is bounded per batch and per site, and
// its rows never become reputation evidence.
func TestEventsEndpointIsBoundedAndNeverFeedsReputation(t *testing.T) {
	ts, s := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	forged := `{"rid":"r","ip":"203.0.113.9","ja4":"` + chromeJA4 + `","score":100,"verdict":"block","sample_rate":1000}`
	if code := postEventsRaw(t, ts, jwt, []byte(`{"events":[`+forged+`,1,"x"]}`)); code != http.StatusAccepted {
		t.Fatalf("http %d", code)
	}
	big := "[" + strings.TrimSuffix(strings.Repeat(`{"rid":"r"},`, MaxEventsPerBatch+1), ",") + "]"
	if code := postEventsRaw(t, ts, jwt, []byte(big)); code != http.StatusRequestEntityTooLarge {
		t.Errorf("oversized batch: http %d, want 413", code)
	}
	s.EventsLimiter = ratelimit.NewBuckets(0.001, 10, 10) // deterministic: a 10-row budget
	if code := postEventsRaw(t, ts, jwt, []byte(`[{"rid":"a"},{"rid":"b"},{"rid":"c"},{"rid":"d"},{"rid":"e"},{"rid":"f"}]`)); code != http.StatusAccepted {
		t.Errorf("within budget: http %d", code)
	}
	if code := postEventsRaw(t, ts, jwt, []byte(`[{"rid":"a"},{"rid":"b"},{"rid":"c"},{"rid":"d"},{"rid":"e"}]`)); code != http.StatusTooManyRequests {
		t.Errorf("over the per-site budget: http %d, want 429", code)
	}
	deadline := time.Now().Add(3 * time.Second)
	var rows []json.RawMessage
	for time.Now().Before(deadline) && len(rows) == 0 {
		rows = s.Sink.Recent()
		time.Sleep(20 * time.Millisecond)
	}
	if len(rows) == 0 || strings.Contains(fmt.Sprint(rows), `"ip":`) {
		t.Errorf("rows = %s", rows)
	}
	if ev := s.Sink.RecentEvidence(); len(ev) != 0 {
		t.Errorf("client rows became reputation evidence: %+v", ev)
	}
}
