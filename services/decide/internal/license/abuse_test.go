package license

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
)

func countingControl(t *testing.T, delay time.Duration) (*httptest.Server, *atomic.Int64) {
	t.Helper()
	var calls atomic.Int64
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		time.Sleep(delay)
		if r.Header.Get("X-Fencepost-Key") == "fp_live_good0000000000000000000000000000" {
			w.Write([]byte(`{"site_id":"s1","plan":"growth","status":"active"}`))
			return
		}
		w.WriteHeader(http.StatusNotFound)
	}))
	t.Cleanup(ts.Close)
	return ts, &calls
}

// Regression (audit H2): oversized or odd keys must never reach the control
// plane nor occupy the cache.
func TestMalformedKeysNeverLeaveTheProcess(t *testing.T) {
	ts, calls := countingControl(t, 0)
	v := NewKeyValidator(ts.URL, "tok")
	for _, k := range []string{
		"fp_live_" + strings.Repeat("a", 1<<20),
		"fp_live_" + strings.Repeat("a", MaxKeyLen-7),
		"fp_live_",
		"fp_live_abc/../x",
		"fp_test_\x00",
		"sk_live_abc",
	} {
		if _, err := v.Validate(context.Background(), k); !errors.Is(err, ErrInvalidKey) {
			t.Errorf("%.20q: err %v, want ErrInvalidKey", k, err)
		}
	}
	if calls.Load() != 0 || v.CacheLen() != 0 {
		t.Errorf("control calls %d, cache %d; want 0 / 0", calls.Load(), v.CacheLen())
	}
	if !WellFormedKey("fp_live_" + strings.Repeat("a", 32)) || !WellFormedKey("fp_test_dev") {
		t.Error("real key shapes must be accepted")
	}
}

func TestEntitlementCacheIsBounded(t *testing.T) {
	ts, _ := countingControl(t, 0)
	v := NewKeyValidator(ts.URL, "tok")
	v.cache = newLRU(100)
	v.upstream = ratelimit.NewBuckets(1e9, 1e9, 1)
	for i := 0; i < 300; i++ {
		v.Validate(context.Background(), fmt.Sprintf("fp_live_rand%028d", i))
	}
	if n := v.CacheLen(); n > 100 {
		t.Errorf("cache holds %d entries, cap 100", n)
	}
	// A real key keeps working (and is cached) under the flood.
	if _, err := v.Validate(context.Background(), "fp_live_good0000000000000000000000000000"); err != nil {
		t.Fatal(err)
	}
	if !v.KnownGood("fp_live_good0000000000000000000000000000") {
		t.Error("good key should be cached as known good")
	}
}

func TestConcurrentLookupsShareOneControlCall(t *testing.T) {
	ts, calls := countingControl(t, 50*time.Millisecond)
	v := NewKeyValidator(ts.URL, "tok")
	var wg sync.WaitGroup
	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			v.Validate(context.Background(), "fp_live_good0000000000000000000000000000")
		}()
	}
	wg.Wait()
	if n := calls.Load(); n != 1 {
		t.Errorf("control calls = %d, want 1", n)
	}
}

func TestCacheMissesHaveAGlobalControlBudget(t *testing.T) {
	ts, calls := countingControl(t, 0)
	v := NewKeyValidator(ts.URL, "tok")
	limited := 0
	for i := 0; i < 200; i++ {
		if _, err := v.Validate(context.Background(), fmt.Sprintf("fp_live_rand%028d", i)); errors.Is(err, ErrRateLimited) {
			limited++
		}
	}
	if n := calls.Load(); n > upstreamBurst+5 {
		t.Errorf("control calls = %d, want at most about the burst (%d)", n, upstreamBurst)
	}
	if limited == 0 {
		t.Error("no lookup was rate limited")
	}
}
