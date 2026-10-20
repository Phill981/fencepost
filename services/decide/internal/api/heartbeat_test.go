package api

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/heartbeat"
)

func TestAuthenticatedCallsRecordAHeartbeat(t *testing.T) {
	var (
		mu    sync.Mutex
		sites []string
	)
	control := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body struct {
			Sites []struct {
				SiteID string `json:"site_id"`
			} `json:"sites"`
		}
		_ = json.NewDecoder(r.Body).Decode(&body)
		mu.Lock()
		for _, s := range body.Sites {
			sites = append(sites, s.SiteID)
		}
		mu.Unlock()
	}))
	defer control.Close()

	ts, s := testServer(t)
	s.Heartbeats = heartbeat.New(control.URL, "tok")
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	if _, code := postDecide(t, ts, "not-a-jwt", map[string]any{"ua": "x"}); code != http.StatusUnauthorized {
		t.Fatalf("bad jwt: %d", code)
	}
	if err := s.Heartbeats.Flush(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(sites) != 0 {
		t.Fatalf("a rejected token must not count as a heartbeat: %v", sites)
	}
	postDecide(t, ts, jwt, map[string]any{"ua": "Mozilla/5.0", "ip": "203.0.113.7", "path": "/"})
	postDecide(t, ts, jwt, map[string]any{"ua": "Mozilla/5.0", "ip": "203.0.113.7", "path": "/"})
	if err := s.Heartbeats.Flush(context.Background()); err != nil {
		t.Fatal(err)
	}
	mu.Lock()
	defer mu.Unlock()
	if len(sites) != 1 || sites[0] != "site_dev" {
		t.Fatalf("heartbeats = %v, want [site_dev]", sites)
	}
}
