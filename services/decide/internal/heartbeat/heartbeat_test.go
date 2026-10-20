package heartbeat

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"
	"time"
)

type fakeControl struct {
	mu      sync.Mutex
	status  int
	batches [][]entry
	tokens  []string
}

func (f *fakeControl) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Sites []entry `json:"sites"`
	}
	_ = json.NewDecoder(r.Body).Decode(&body)
	f.mu.Lock()
	defer f.mu.Unlock()
	f.batches = append(f.batches, body.Sites)
	f.tokens = append(f.tokens, r.Header.Get("X-Internal-Token"))
	if r.URL.Path != "/internal/v1/heartbeats" {
		w.WriteHeader(http.StatusNotFound)
		return
	}
	w.WriteHeader(f.status)
}

func TestNilReporterIsANoop(t *testing.T) {
	r := New("", "tok")
	if r != nil {
		t.Fatal("no control URL must mean no reporter")
	}
	r.Seen("site_a")
	if err := r.Flush(context.Background()); err != nil {
		t.Fatal(err)
	}
	r.Run(context.Background(), time.Second) // returns at once
}

func TestFlushSendsLatestPerSiteOnce(t *testing.T) {
	fc := &fakeControl{status: http.StatusOK}
	srv := httptest.NewServer(fc)
	defer srv.Close()
	r := New(srv.URL+"/", "tok")
	clock := time.Date(2026, 10, 20, 12, 0, 0, 0, time.UTC)
	r.now = func() time.Time { return clock }

	r.Seen("site_a")
	clock = clock.Add(30 * time.Second)
	r.Seen("site_a")
	r.Seen("site_b")
	r.Seen("")
	if err := r.Flush(context.Background()); err != nil {
		t.Fatal(err)
	}
	if err := r.Flush(context.Background()); err != nil { // nothing new: no request
		t.Fatal(err)
	}
	if len(fc.batches) != 1 || len(fc.batches[0]) != 2 {
		t.Fatalf("batches = %+v", fc.batches)
	}
	for _, e := range fc.batches[0] {
		if !e.SeenAt.Equal(clock) {
			t.Errorf("%s seen_at = %v, want %v", e.SiteID, e.SeenAt, clock)
		}
	}
	if fc.tokens[0] != "tok" {
		t.Errorf("internal token = %q", fc.tokens[0])
	}
}

func TestFailedFlushIsRetried(t *testing.T) {
	fc := &fakeControl{status: http.StatusServiceUnavailable}
	srv := httptest.NewServer(fc)
	defer srv.Close()
	r := New(srv.URL, "tok")
	r.Seen("site_a")
	if err := r.Flush(context.Background()); err == nil {
		t.Fatal("a 503 must be an error")
	}
	fc.mu.Lock()
	fc.status = http.StatusOK
	fc.mu.Unlock()
	if err := r.Flush(context.Background()); err != nil {
		t.Fatal(err)
	}
	if len(fc.batches) != 2 || len(fc.batches[1]) != 1 || fc.batches[1][0].SiteID != "site_a" {
		t.Fatalf("retry batches = %+v", fc.batches)
	}
}

func TestRunFlushesOnShutdown(t *testing.T) {
	fc := &fakeControl{status: http.StatusOK}
	srv := httptest.NewServer(fc)
	defer srv.Close()
	r := New(srv.URL, "tok")
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { r.Run(ctx, time.Hour); close(done) }()
	r.Seen("site_a")
	cancel()
	<-done
	fc.mu.Lock()
	defer fc.mu.Unlock()
	if len(fc.batches) != 1 {
		t.Fatalf("shutdown flush batches = %+v", fc.batches)
	}
}

func TestConcurrentSeen(t *testing.T) {
	r := New("http://127.0.0.1:1", "tok")
	var wg sync.WaitGroup
	for i := range 8 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for range 1000 {
				r.Seen([]string{"a", "b", "c"}[i%3])
			}
		}()
	}
	wg.Wait()
	if len(r.pending) != 3 {
		t.Fatalf("pending = %d sites", len(r.pending))
	}
}
