package main

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"log/slog"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"slices"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/api"
	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/redisx"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
	"github.com/fencepost-dev/fencepost/services/decide/internal/wba"
)

// inProcess is a decide built from the production packages and served on a
// loopback port, so the load includes the real HTTP stack, JSON and the
// network round trip to Redis, but no control plane.
type inProcess struct {
	URL    string
	JWT    string
	Signer *signer
	// RedisRTT is "p50 / p99" of sequential PINGs before the run: the
	// round trip every Redis call pays on this machine.
	RedisRTT string
	// Breaker is the fail-fast hook on the Redis client (nil: none).
	Breaker *redisx.Breaker
	cleanup []func()
}

func (p *inProcess) Close() {
	for i := len(p.cleanup) - 1; i >= 0; i-- {
		p.cleanup[i]()
	}
}

// startInProcess builds the server. redisURL "" means the in-memory stores
// (a decide without REDIS_URL); otherwise every Redis-backed store and the
// reputation layer use that Redis through the production client options.
func startInProcess(ctx context.Context, botsPath, redisURL string, storeTimeout time.Duration, breaker int) (*inProcess, error) {
	p := &inProcess{}

	// A local Web Bot Auth key directory, trusted for ChatGPT-User (the only
	// family that signs today), so the signed class verifies end to end.
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	dir := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != wba.DirectoryPath {
			http.NotFound(w, r)
			return
		}
		fmt.Fprintf(w, `{"keys":[{"kty":"OKP","crv":"Ed25519","x":"%s"}]}`, base64.RawURLEncoding.EncodeToString(pub))
	}))
	p.cleanup = append(p.cleanup, dir.Close)
	origin, err := wba.NormalizeOrigin(dir.URL)
	if err != nil {
		return nil, err
	}
	p.Signer = &signer{priv: priv, keyid: wba.ThumbprintKey(pub), origin: origin}

	tmp, err := os.MkdirTemp("", "fp-loadtest-")
	if err != nil {
		return nil, err
	}
	p.cleanup = append(p.cleanup, func() { os.RemoveAll(tmp) })
	patched, err := trustOrigin(botsPath, "openai:chatgpt-user", origin)
	if err != nil {
		return nil, err
	}
	tablesPath := filepath.Join(tmp, "bots.json")
	if err := os.WriteFile(tablesPath, patched, 0o600); err != nil {
		return nil, err
	}
	store, err := tables.Load(tablesPath, "")
	if err != nil {
		return nil, err
	}

	sink := events.NewSink("")
	p.cleanup = append(p.cleanup, sink.Close)
	s := &api.Server{
		JWTSecret:    []byte("loadtest-secret"),
		Tables:       store,
		Policies:     policy.NewProvider("", ""),
		Keys:         license.NewKeyValidator("", ""),
		Limiter:      ratelimit.NewMemory(),
		Sink:         sink,
		Meter:        events.NewMeter(nil),
		Behaviour:    behaviour.NewMemory(),
		JA4:          ja4.NewMemory(),
		StoreTimeout: storeTimeout,
	}
	if redisURL != "" {
		opts, err := redis.ParseURL(redisURL)
		if err != nil {
			return nil, err
		}
		rdb := redis.NewClient(redisx.HotPathOptions(opts))
		if err := rdb.Ping(ctx).Err(); err != nil {
			return nil, fmt.Errorf("redis %s: %w", redisURL, err)
		}
		p.cleanup = append(p.cleanup, func() { rdb.Close() })
		p.RedisRTT = pingRTT(ctx, rdb, 2000)
		if breaker > 0 {
			p.Breaker = redisx.NewBreaker("redis", breaker, redisx.DefaultCooldown)
			rdb.AddHook(p.Breaker)
		}
		s.Limiter = ratelimit.NewRedis(rdb)
		s.Behaviour = behaviour.NewRedis(rdb)
		s.JA4 = ja4.NewRedis(rdb)
		s.Meter = events.NewMeter(rdb)
		s.Reputations = map[string]*reputation.Client{license.DefaultRegion: reputation.New(reputation.NewRedisKV(rdb))}
	}
	s.WBA = wba.NewService(store.Current, "")
	s.WBA.Store.Client = dir.Client()
	s.WBA.Store.Keys(origin)
	s.WBA.Store.Wait()

	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return nil, err
	}
	// The same server timeouts as cmd/decide.
	srv := &http.Server{Handler: s.Router(), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second,
		WriteTimeout: 15 * time.Second, IdleTimeout: 60 * time.Second,
		ErrorLog: slog.NewLogLogger(slog.Default().Handler(), slog.LevelWarn)}
	go srv.Serve(ln)
	p.cleanup = append(p.cleanup, func() {
		c, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		defer cancel()
		srv.Shutdown(c)
	})
	p.URL = "http://" + ln.Addr().String()

	p.JWT, err = license.Issue(s.JWTSecret, "site_dev", "growth", store.Current().Version, time.Now())
	if err != nil {
		return nil, err
	}
	return p, nil
}

// trustOrigin returns the bots.json with origin as the only WBA origin of family.
func trustOrigin(path, family, origin string) ([]byte, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var doc map[string]any
	if err := json.Unmarshal(data, &doc); err != nil {
		return nil, err
	}
	fams, _ := doc["families"].([]any)
	found := false
	for _, f := range fams {
		m, _ := f.(map[string]any)
		if m["id"] == family {
			m["wba_origins"] = []string{origin}
			found = true
		}
	}
	if !found {
		return nil, fmt.Errorf("%s: no family %s", path, family)
	}
	return json.Marshal(doc)
}

// startSignerOnly is the signer for a remote target (see externalSigner).
func startSignerOnly() (*signer, error) {
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		return nil, err
	}
	return &signer{priv: priv, keyid: wba.ThumbprintKey(pub), origin: "https://chatgpt.com"}, nil
}

func pingRTT(ctx context.Context, rdb *redis.Client, n int) string {
	lat := make([]time.Duration, 0, n)
	for range n {
		t := time.Now()
		if rdb.Ping(ctx).Err() != nil {
			continue
		}
		lat = append(lat, time.Since(t))
	}
	slices.Sort(lat)
	if len(lat) == 0 {
		return "unreachable"
	}
	return fmt.Sprintf("p50 %.3f ms / p99 %.3f ms", ms(pct(lat, .5)), ms(pct(lat, .99)))
}
