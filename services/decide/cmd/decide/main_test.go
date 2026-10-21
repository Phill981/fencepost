package main

import (
	"net"
	"net/http"
	"net/http/httptest"
	"slices"
	"testing"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/api"
)

func TestInsecureDefaults(t *testing.T) {
	cases := []struct {
		jwt, tok string
		want     []string
	}{
		{devJWTSecret, devInternalToken, []string{"FENCEPOST_JWT_SECRET", "INTERNAL_TOKEN"}},
		{"", "tok-1", []string{"FENCEPOST_JWT_SECRET"}},
		{"from-vault", devInternalToken, []string{"INTERNAL_TOKEN"}},
		{"from-vault", "tok-1", nil},
	}
	for _, c := range cases {
		if got := insecureDefaults(c.jwt, c.tok); !slices.Equal(got, c.want) {
			t.Errorf("insecureDefaults(%q, %q) = %v, want %v", c.jwt, c.tok, got, c.want)
		}
	}
	if devEnvironments["production"] || !devEnvironments["test"] {
		t.Error("devEnvironments must allow dev/test only")
	}
}

func TestStoreTimeoutFromEnv(t *testing.T) {
	for v, want := range map[string]time.Duration{
		"": api.DefaultStoreTimeout, "25ms": 25 * time.Millisecond,
		"soon": api.DefaultStoreTimeout, "0s": api.DefaultStoreTimeout, "-5ms": api.DefaultStoreTimeout,
	} {
		t.Setenv("REDIS_HOT_PATH_TIMEOUT", v)
		if got := storeTimeout(); got != want {
			t.Errorf("REDIS_HOT_PATH_TIMEOUT=%q: %v, want %v", v, got, want)
		}
	}
}

func TestHotPathRedisOptions(t *testing.T) {
	o, err := redis.ParseURL("redis://localhost:6379/0")
	if err != nil {
		t.Fatal(err)
	}
	hotPathRedis(o)
	if !o.ContextTimeoutEnabled || o.ReadTimeout != 200*time.Millisecond || o.WriteTimeout != 200*time.Millisecond ||
		o.PoolTimeout != 100*time.Millisecond || o.DialTimeout != time.Second || o.MaxRetries != 1 {
		t.Errorf("hot-path defaults not applied: %+v", o)
	}
	o, _ = redis.ParseURL("redis://localhost:6379/0?read_timeout=1s&max_retries=-1")
	hotPathRedis(o)
	if o.ReadTimeout != time.Second || o.MaxRetries != -1 {
		t.Errorf("URL values overridden: read %v retries %d", o.ReadTimeout, o.MaxRetries)
	}
}

func TestHealthcheck(t *testing.T) {
	ok := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Write([]byte(`{"ok":true}`))
	}))
	defer ok.Close()
	down := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusServiceUnavailable)
	}))
	defer down.Close()
	_, okPort, _ := net.SplitHostPort(ok.Listener.Addr().String())
	_, downPort, _ := net.SplitHostPort(down.Listener.Addr().String())

	cases := map[string]int{
		":" + okPort:          0, // wildcard ADDR is probed on loopback
		"127.0.0.1:" + okPort: 0,
		":" + downPort:        1,
		"127.0.0.1:1":         1, // nothing listening
		"not-an-address":      1,
	}
	for addr, want := range cases {
		if got := healthcheck(addr); got != want {
			t.Errorf("healthcheck(%q) = %d, want %d", addr, got, want)
		}
	}
}

// Regression (audit L1): an unset FENCEPOST_ENVIRONMENT next to a control
// plane must not count as dev, or the shipped JWT secret would be accepted.
func TestDeployEnvironmentDefaultsToProductionWithAControlPlane(t *testing.T) {
	cases := []struct{ value, control, want string }{
		{"", "http://control:8000", "production"},
		{"", "", "dev"},
		{"dev", "http://control:8000", "dev"},
		{" Staging ", "", "staging"},
	}
	for _, c := range cases {
		got := deployEnvironment(c.value, c.control)
		if got != c.want {
			t.Errorf("deployEnvironment(%q, %q) = %q, want %q", c.value, c.control, got, c.want)
		}
		if c.value == "" && c.control != "" && devEnvironments[got] {
			t.Errorf("dev secrets would be accepted with CONTROL_URL set and no environment")
		}
	}
}
