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

func TestHeartbeatEndpoint(t *testing.T) {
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
	post := func(auth string) int {
		req, _ := http.NewRequest(http.MethodPost, ts.URL+"/v1/heartbeat", nil)
		if auth != "" {
			req.Header.Set("Authorization", "Bearer "+auth)
		}
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		resp.Body.Close()
		return resp.StatusCode
	}
	if code := post(""); code != http.StatusUnauthorized {
		t.Fatalf("no token: %d", code)
	}
	if code := post("not-a-jwt"); code != http.StatusUnauthorized {
		t.Fatalf("bad token: %d", code)
	}
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	if code := post(jwt); code != http.StatusNoContent {
		t.Fatalf("heartbeat: %d, want 204", code)
	}
	if err := s.Heartbeats.Flush(context.Background()); err != nil {
		t.Fatal(err)
	}
	mu.Lock()
	defer mu.Unlock()
	if len(sites) != 1 || sites[0] != "site_dev" {
		t.Fatalf("heartbeats = %v, want [site_dev]", sites)
	}
}
