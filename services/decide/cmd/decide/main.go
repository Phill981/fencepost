// Command decide is the Fencepost hot-path Decision API (build plan §6).
package main

import (
	"context"
	"crypto/hmac"
	"crypto/sha256"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/api"
	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/heartbeat"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/model"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/redisx"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tablesync"
	"github.com/fencepost-dev/fencepost/services/decide/internal/telemetry"
	"github.com/fencepost-dev/fencepost/services/decide/internal/wba"
)

func env(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func main() {
	// `decide healthcheck` probes a running instance and exits 0/1: the image
	// is distroless (no shell, no curl), so this is what a container
	// HEALTHCHECK runs.
	if len(os.Args) > 1 && os.Args[1] == "healthcheck" {
		os.Exit(healthcheck(env("ADDR", ":8080")))
	}

	logLevel := slog.LevelInfo
	if env("LOG_LEVEL", "") == "debug" {
		logLevel = slog.LevelDebug
	}
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: logLevel})))

	var (
		addr          = env("ADDR", ":8080")
		jwtSecret     = env("FENCEPOST_JWT_SECRET", devJWTSecret)
		controlURL    = env("CONTROL_URL", "")
		internalToken = env("INTERNAL_TOKEN", devInternalToken)
		botsFile      = env("BOTS_FILE", "")
		redisURL      = env("REDIS_URL", "")
		// The default region's ClickHouse (CLICKHOUSE_URL_EU, else the
		// pre-region CLICKHOUSE_URL). Event sinks read their per-region config
		// themselves (events.RegionConfigsFromEnv).
		clickhouseURL = env("CLICKHOUSE_URL_EU", env("CLICKHOUSE_URL", ""))
		wbaExtra      = env("WBA_EXTRA_ORIGINS", "")
		wbaDisabled   = env("WBA_DISABLED", "") != ""
	)

	// Table publisher (multi-PoP): TABLES_S3_BUCKET switches it on; without
	// it the tables come from disk exactly as before.
	syncCfg, syncOn, err := tablesync.ConfigFromEnv(os.Getenv)
	if err != nil {
		slog.Error("tables: bad publisher configuration", "err", err)
		os.Exit(1)
	}
	environment := deployEnvironment(os.Getenv("FENCEPOST_ENVIRONMENT"), controlURL)
	if !devEnvironments[environment] {
		if insecure := insecureDefaults(jwtSecret, internalToken); len(insecure) > 0 {
			slog.Error("refusing to start with the shipped dev secrets", "environment", environment, "set", insecure)
			os.Exit(1)
		}
		if syncOn && syncCfg.PublicKey == nil {
			slog.Error("refusing to start: TABLES_S3_BUCKET is set but TABLES_PUBLIC_KEY is not (unsigned bundles are for dev/test only)",
				"environment", environment)
			os.Exit(1)
		}
	}

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	// Optional tracing (OTEL_EXPORTER_OTLP_ENDPOINT). Never fails the boot;
	// must run before the tables load and srv.Router() so both see it.
	shutdownTracing := telemetry.Setup(ctx, telemetry.FromEnv())

	// Bot-family tables: BOTS_FILE → ../../packages/bots/bots.json → embedded.
	fallback := filepath.Join("..", "..", "packages", "bots", "bots.json")
	store, err := tables.Load(botsFile, fallback)
	if err != nil {
		slog.Error("tables: load failed", "err", err)
		os.Exit(1)
	}
	hup := make(chan os.Signal, 1)
	signal.Notify(hup, syscall.SIGHUP)
	go store.Watch(ctx, hup)

	// Optional Redis for rate counters and metering.
	var rdb *redis.Client
	var limiter ratelimit.Counter = ratelimit.NewMemory()
	if redisURL != "" {
		opts, err := redis.ParseURL(redisURL)
		if err != nil {
			slog.Error("redis: bad REDIS_URL", "err", err)
			os.Exit(1)
		}
		rdb = redis.NewClient(hotPathRedis(opts))
		withBreaker(rdb, "redis")
		if err := rdb.Ping(ctx).Err(); err != nil {
			slog.Warn("redis: unreachable, using in-memory counters", "err", err)
			rdb = nil
		} else {
			limiter = ratelimit.NewRedis(rdb)
			slog.Info("redis connected")
		}
	}

	// Data residency: one event sink (ClickHouse and/or Kafka topic) per
	// configured data region; each batch goes to the sink of the region in
	// the site's license, and a region without a sink drops its rows (never
	// writes them elsewhere). Pay-per-crawl (beta) ledger rows follow the
	// same rule: decide is the only party that sees the price evaluation, so
	// it writes those rows itself (crawl_ledger table, per region).
	events.SetUAHashKey(uaHashKey(os.Getenv("UA_HASH_KEY"), jwtSecret))
	sink, ledger := events.NewRegionalSinks(events.RegionConfigsFromEnv(os.Getenv))
	slog.Info("data regions with an event sink", "regions", sink.Regions(), "ledger", ledger.Regions())
	meter := events.NewMeter(rdb)
	go meter.Run(ctx, time.Minute)

	// Layer 4-5 detectors. Behaviour and JA4 state lives in Redis when it is
	// available so every PoP node shares it, and in process memory otherwise.
	// Shared reputation needs Redis (the scorer writes the keys); without it
	// the layer stays nil and simply contributes nothing.
	var (
		behaviourTracker behaviour.Tracker = behaviour.NewMemory()
		ja4Tracker       ja4.Tracker       = ja4.NewMemory()
	)
	if rdb != nil {
		behaviourTracker = behaviour.NewRedis(rdb)
		ja4Tracker = ja4.NewRedis(rdb)
	}
	reputations := regionalReputation(ctx, rdb)
	policies := policy.NewProvider(controlURL, internalToken)
	if syncOn {
		syncCfg.Environment = environment
		startTableSync(ctx, syncCfg, store, policies)
	}

	// SDK heartbeats to the control plane (connected / stale in the dashboard).
	heartbeats := heartbeat.New(controlURL, internalToken)
	hbCtx, hbStop := context.WithCancel(context.Background())
	hbDone := make(chan struct{})
	go func() { heartbeats.Run(hbCtx, heartbeat.DefaultInterval); close(hbDone) }()

	srv := &api.Server{
		JWTSecret:    []byte(jwtSecret),
		Tables:       store,
		Policies:     policies,
		Keys:         license.NewKeyValidator(controlURL, internalToken),
		Revocations:  license.NewRevocations(controlURL, internalToken),
		Limiter:      limiter,
		Sink:         sink,
		Ledger:       ledger,
		Meter:        meter,
		Behaviour:    behaviourTracker,
		JA4:          ja4Tracker,
		Reputations:  reputations,
		StoreTimeout: storeTimeout(),
		Heartbeats:   heartbeats,
	}
	if !wbaDisabled {
		srv.WBA = wba.NewService(store.Current, wbaExtra)
		if rdb != nil {
			srv.WBA.Replay = wba.NewRedisReplay(rdb) // one nonce set for every instance
		}
	}
	// Feature logging + shadow model (FEATURE_LOGGING, FEATURE_LOG_RATE,
	// MODEL_FILE). Shadow only: never changes a verdict. nil when both are off.
	srv.Shadow = model.New(model.ConfigFromEnv(clickhouseURL))

	httpSrv := &http.Server{
		Addr:              addr,
		Handler:           srv.Router(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      15 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	go func() {
		slog.Info("decide listening", "addr", addr,
			"control_url", controlURL != "", "redis", rdb != nil, "clickhouse", clickhouseURL != "")
		if err := httpSrv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			slog.Error("server error", "err", err)
			stop()
		}
	}()

	<-ctx.Done()
	slog.Info("shutting down")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := httpSrv.Shutdown(shutdownCtx); err != nil {
		slog.Warn("shutdown: forced", "err", err)
	}
	hbStop() // final heartbeat flush, after the last request
	<-hbDone
	sink.Close()
	ledger.Close()
	srv.Shadow.Close()
	flushCtx, cancel2 := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel2()
	meter.Flush(flushCtx)
	if err := shutdownTracing(flushCtx); err != nil {
		slog.Warn("telemetry: flush on shutdown failed", "err", err)
	}
	slog.Info("bye")
}

// uaHashKey is the key of the events' ua_hash (events.UAHash): UA_HASH_KEY
// when set, else derived from the JWT secret, so every decide of a
// deployment hashes alike without another secret to distribute. Changing
// it splits distinct-UA counts at the change, nothing else.
func uaHashKey(explicit, jwtSecret string) []byte {
	if explicit != "" {
		return []byte(explicit)
	}
	m := hmac.New(sha256.New, []byte(jwtSecret))
	m.Write([]byte("fencepost/ua-hash/v1"))
	return m.Sum(nil)
}

// hotPathRedis applies the request-path client timeouts
// (redisx.HotPathOptions).
func hotPathRedis(o *redis.Options) *redis.Options { return redisx.HotPathOptions(o) }

// startTableSync loads the latest published bundle (bounded, falling back to
// TABLES_CACHE_DIR and then to the local tables) and keeps following it: a
// Redis subscription to TABLES_CHANNEL on TABLES_REDIS_URL (else REDIS_URL)
// plus a poll every TABLES_POLL_INTERVAL for missed notifications.
func startTableSync(ctx context.Context, cfg tablesync.Config, store *tables.Store, policies *policy.Provider) {
	cfg.S3.HTTP = &http.Client{Timeout: 30 * time.Second}
	syncer := tablesync.New(cfg, store, policies)
	syncer.Boot(ctx, 5*time.Second)
	var notify <-chan string
	if u := env("TABLES_REDIS_URL", env("REDIS_URL", "")); u != "" {
		if opts, err := redis.ParseURL(u); err != nil {
			slog.Warn("tables: bad Redis URL for notifications, polling only", "err", err)
		} else {
			// Its own client with go-redis defaults: a subscription is a
			// long-lived read, not a hot-path call.
			notify = subscribe(ctx, redis.NewClient(opts), cfg.Channel)
		}
	}
	slog.Info("tables: following the table publisher", "bucket", cfg.S3.Bucket, "prefix", cfg.Prefix,
		"signed", cfg.PublicKey != nil, "notifications", notify != nil, "poll", cfg.Poll.String(), "seq", syncer.Seq())
	go syncer.Run(ctx, notify)
}

// subscribe forwards the channel's payloads; go-redis resubscribes after a
// dropped connection by itself, and a burst collapses into one pending sync.
func subscribe(ctx context.Context, rdb *redis.Client, channel string) <-chan string {
	ps := rdb.Subscribe(ctx, channel)
	out := make(chan string, 1)
	go func() {
		defer ps.Close()
		ch := ps.Channel()
		for {
			select {
			case <-ctx.Done():
				return
			case msg, ok := <-ch:
				if !ok {
					return
				}
				select {
				case out <- msg.Payload:
				default:
				}
			}
		}
	}()
	return out
}

// withBreaker adds the fail-fast breaker (redisx.Breaker) to a hot-path
// client. REDIS_BREAKER_FAILURES sets how many consecutive network failures
// open it (default 50); 0 or a negative value switches it off.
func withBreaker(c *redis.Client, name string) {
	n := redisx.DefaultFailures
	if v := env("REDIS_BREAKER_FAILURES", ""); v != "" {
		parsed, err := strconv.Atoi(v)
		if err != nil {
			slog.Warn("bad REDIS_BREAKER_FAILURES, using default", "value", v, "default", n)
		} else {
			n = parsed
		}
	}
	if n <= 0 {
		return
	}
	c.AddHook(redisx.NewBreaker(name, n, redisx.DefaultCooldown))
}

// storeTimeout reads REDIS_HOT_PATH_TIMEOUT (a Go duration, e.g. "10ms"):
// the Redis budget of one decision. Unset, invalid or non-positive → the
// default (api.DefaultStoreTimeout).
func storeTimeout() time.Duration {
	v := env("REDIS_HOT_PATH_TIMEOUT", "")
	if v == "" {
		return api.DefaultStoreTimeout
	}
	d, err := time.ParseDuration(v)
	if err != nil || d <= 0 {
		slog.Warn("bad REDIS_HOT_PATH_TIMEOUT, using default", "value", v, "default", api.DefaultStoreTimeout)
		return api.DefaultStoreTimeout
	}
	return d
}

// regionalReputation builds one shared-reputation reader per data region.
// Each region's scorer writes fp:rep:* into that region's Redis, and a site
// only ever reads its own region's (the lookup key, the visitor's IP prefix,
// is personal data, so a cross-region lookup is itself a transfer).
//
//	REPUTATION_REDIS_URL_<R>  Redis holding region R's fp:rep:* keys
//
// The default region falls back to REDIS_URL (the pre-region behaviour); any
// other region without its own URL has no reputation layer.
func regionalReputation(ctx context.Context, rdb *redis.Client) map[string]*reputation.Client {
	out := map[string]*reputation.Client{}
	for _, region := range license.Regions {
		u := env("REPUTATION_REDIS_URL_"+strings.ToUpper(region), "")
		if u == "" {
			if region == license.DefaultRegion && rdb != nil {
				out[region] = reputation.New(reputation.NewRedisKV(rdb))
			}
			continue
		}
		opts, err := redis.ParseURL(u)
		if err != nil {
			slog.Error("reputation: bad Redis URL, layer off for region", "region", region, "err", err)
			continue
		}
		c := redis.NewClient(hotPathRedis(opts))
		withBreaker(c, "reputation:"+region)
		if err := c.Ping(ctx).Err(); err != nil {
			// Still wired: lookups fail open and recover when Redis returns.
			slog.Warn("reputation: Redis unreachable for region", "region", region, "err", err)
		}
		out[region] = reputation.New(reputation.NewRedisKV(c))
	}
	regions := make([]string, 0, len(out))
	for r := range out {
		regions = append(regions, r)
	}
	slog.Info("shared reputation per data region", "regions", regions)
	return out
}

const (
	devJWTSecret     = "dev-secret-change-me"
	devInternalToken = "dev-internal-token"
)

// devEnvironments may run with the shipped dev secrets (the sim lab included).
var devEnvironments = map[string]bool{"dev": true, "test": true}

// deployEnvironment is FENCEPOST_ENVIRONMENT, lower-cased. Unset, it is
// "production" as soon as a control plane is configured (a real deployment:
// the shipped JWT secret would let anyone mint license tokens for any site)
// and "dev" only for the stand-alone dev mode without CONTROL_URL. Running
// against a control plane with dev secrets needs an explicit
// FENCEPOST_ENVIRONMENT=dev (the sim lab sets it).
func deployEnvironment(value, controlURL string) string {
	if v := strings.ToLower(strings.TrimSpace(value)); v != "" {
		return v
	}
	if controlURL != "" {
		return "production"
	}
	return "dev"
}

// insecureDefaults names the secrets still at their shipped dev value (or empty).
// healthcheck GETs /healthz of the instance listening on addr (a wildcard host
// is probed on loopback) and returns the process exit code: 0 healthy, 1 not.
func healthcheck(addr string) int {
	host, port, err := net.SplitHostPort(addr)
	if err != nil {
		return 1
	}
	if host == "" || host == "0.0.0.0" || host == "::" {
		host = "127.0.0.1"
	}
	client := &http.Client{Timeout: 3 * time.Second}
	resp, err := client.Get("http://" + net.JoinHostPort(host, port) + "/healthz")
	if err != nil {
		return 1
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return 1
	}
	return 0
}

func insecureDefaults(jwtSecret, internalToken string) []string {
	var out []string
	if jwtSecret == "" || jwtSecret == devJWTSecret {
		out = append(out, "FENCEPOST_JWT_SECRET")
	}
	if internalToken == "" || internalToken == devInternalToken {
		out = append(out, "INTERNAL_TOKEN")
	}
	return out
}
