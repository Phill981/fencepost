package api

import (
	"bytes"
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

// Fakes for the Redis-backed stores: the in-memory implementation plus a
// fixed delay per call, standing in for one network round trip. The delay
// honours ctx like go-redis does with ContextTimeoutEnabled.

func storeDelay(ctx context.Context, d time.Duration) bool {
	if d <= 0 {
		return true
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-t.C:
		return true
	case <-ctx.Done():
		return false
	}
}

type slowLimiter struct {
	ratelimit.Counter
	d time.Duration
}

func (l slowLimiter) Hit(ctx context.Context, key string) int {
	if !storeDelay(ctx, l.d) {
		return 0
	}
	return l.Counter.Hit(ctx, key)
}

type slowBehaviour struct {
	behaviour.Tracker
	d time.Duration
}

func (b slowBehaviour) Observe(ctx context.Context, key, path string, hp []string) []score.Signal {
	if !storeDelay(ctx, b.d) {
		return nil
	}
	return b.Tracker.Observe(ctx, key, path, hp)
}

type slowJA4 struct {
	ja4.Tracker
	d time.Duration
}

func (j slowJA4) Observe(ctx context.Context, fp, ua string) ja4.Stats {
	if !storeDelay(ctx, j.d) {
		return ja4.Stats{}
	}
	return j.Tracker.Observe(ctx, fp, ua)
}

// slowRepKV answers every key with a low (no-signal) reputation, so each
// lookup is a real read that the 60 s cache then remembers.
type slowRepKV struct{ d time.Duration }

func (k slowRepKV) Get(ctx context.Context, _ string) (string, bool, error) {
	if !storeDelay(ctx, k.d) {
		return "", false, ctx.Err()
	}
	return "10", true, nil
}

// remoteStateServer wires every layer 3-5 store with the given per-call delay.
func remoteStateServer(tb testing.TB, d time.Duration) (*Server, string) {
	tb.Helper()
	store, err := tables.Load("", "")
	if err != nil {
		tb.Fatal(err)
	}
	sink := events.NewSink("")
	tb.Cleanup(sink.Close)
	s := &Server{
		JWTSecret:  []byte("test-secret"),
		Tables:     store,
		Policies:   policy.NewProvider("", ""),
		Keys:       license.NewKeyValidator("", ""),
		Limiter:    slowLimiter{ratelimit.NewMemory(), d},
		Sink:       sink,
		Meter:      events.NewMeter(nil),
		Behaviour:  slowBehaviour{behaviour.NewMemory(), d},
		JA4:        slowJA4{ja4.NewMemory(), d},
		Reputation: reputation.New(slowRepKV{d}),
	}
	jwt, err := license.Issue(s.JWTSecret, "site_dev", "growth", store.Current().Version, time.Now())
	if err != nil {
		tb.Fatal(err)
	}
	return s, "Bearer " + jwt
}

// inconclusiveBody is a browser-looking request that layers 1-3 leave
// unresolved, so every late layer runs: behaviour, JA4, h2fp (on the JA4
// tracker) and both reputation reads. n varies the source /48 and the JA4 so
// the reputation cache never answers, i.e. the worst case of the load test.
func inconclusiveBody(buf []byte, n int) []byte {
	return fmt.Appendf(buf[:0], `{"site":"site_dev","rid":"r%d","ip":"2001:db8:%x:%x::9","method":"GET",`+
		`"path":"/blog/post?x=1","ua":%q,"ja4":"t13d1516h2_8daaf6152771_%012x","h2":%q,`+
		`"hdr":[["accept","text/html"],["accept-language","en-US"]]}`,
		n, (n>>16)&0xffff, n&0xffff, h2ChromeUA, n, h2ChromeFP)
}

func benchRemoteState(b *testing.B, d time.Duration) {
	s, auth := remoteStateServer(b, d)
	benchInconclusive(b, s, auth)
}

func benchInconclusive(b *testing.B, s *Server, auth string) {
	h := s.Router()
	var buf []byte

	b.ReportAllocs()
	b.ResetTimer()
	for i := 0; i < b.N; i++ {
		buf = inconclusiveBody(buf, i)
		req := httptest.NewRequest(http.MethodPost, "/v1/decide", bytes.NewReader(buf))
		req.Header.Set("Authorization", auth)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		if w.Code != http.StatusOK {
			b.Fatalf("status %d: %s", w.Code, w.Body)
		}
	}
}

// BenchmarkDecideInMemory is the deployment without REDIS_URL: in-memory
// rate counter, behaviour and JA4 trackers, no reputation layer.
func BenchmarkDecideInMemory(b *testing.B) {
	s, auth := remoteStateServer(b, 0)
	s.Limiter, s.Behaviour, s.JA4, s.Reputation = ratelimit.NewMemory(), behaviour.NewMemory(), ja4.NewMemory(), nil
	benchInconclusive(b, s, auth)
}

// BenchmarkDecideRemoteStateMemory is the zero-latency baseline of the
// remote-store benchmarks: same fakes and request, no delay.
func BenchmarkDecideRemoteStateMemory(b *testing.B) { benchRemoteState(b, 0) }

// BenchmarkDecideRemoteState200us adds 200 µs per store call (a same-PoP Redis).
func BenchmarkDecideRemoteState200us(b *testing.B) { benchRemoteState(b, 200*time.Microsecond) }

// BenchmarkDecideRemoteState1ms adds 1 ms per store call (a congested or
// cross-AZ Redis): the request cost is dominated by round trips in series.
func BenchmarkDecideRemoteState1ms(b *testing.B) { benchRemoteState(b, time.Millisecond) }
