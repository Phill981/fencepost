package main

import (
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
