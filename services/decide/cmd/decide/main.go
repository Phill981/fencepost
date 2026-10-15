// Command decide is the Fencepost hot-path Decision API (build plan §6).
package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"syscall"
	"time"

	"github.com/redis/go-redis/v9"

	"github.com/fencepost-dev/fencepost/services/decide/internal/api"
	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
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
	logLevel := slog.LevelInfo
	if env("LOG_LEVEL", "") == "debug" {
		logLevel = slog.LevelDebug
	}
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: logLevel})))

	var (
		addr          = env("ADDR", ":8080")
		jwtSecret     = env("FENCEPOST_JWT_SECRET", "dev-secret-change-me")
		controlURL    = env("CONTROL_URL", "")
		internalToken = env("INTERNAL_TOKEN", "dev-internal-token")
		botsFile      = env("BOTS_FILE", "")
		redisURL      = env("REDIS_URL", "")
		clickhouseURL = env("CLICKHOUSE_URL", "")
		eventsSink    = env("EVENTS_SINK", "clickhouse")
		kafkaBrokers  = env("KAFKA_BROKERS", "")
		kafkaTopic    = env("KAFKA_TOPIC", "fencepost.events")
		wbaExtra      = env("WBA_EXTRA_ORIGINS", "")
		wbaDisabled   = env("WBA_DISABLED", "") != ""
	)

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
		rdb = redis.NewClient(opts)
		if err := rdb.Ping(ctx).Err(); err != nil {
			slog.Warn("redis: unreachable, using in-memory counters", "err", err)
			rdb = nil
		} else {
			limiter = ratelimit.NewRedis(rdb)
			slog.Info("redis connected")
		}
	}

	var brokers []string
	for _, b := range strings.Split(kafkaBrokers, ",") {
		if b = strings.TrimSpace(b); b != "" {
			brokers = append(brokers, b)
		}
	}
	sink := events.NewSinkWith(clickhouseURL, eventsSink, brokers, kafkaTopic)
	slog.Info("events sink", "destination", events.ParseSink(eventsSink), "brokers", len(brokers))
	// Pay-per-crawl (beta) ledger: decide is the only party that sees the
	// price evaluation, so it writes those rows itself (crawl_ledger table).
	ledger := events.NewTableSink(clickhouseURL, events.LedgerTable)
	meter := events.NewMeter(rdb)
	go meter.Run(ctx, time.Minute)

	// Layer 4-5 detectors. Behaviour and JA4 state lives in Redis when it is
	// available so every PoP node shares it, and in process memory otherwise.
	// Shared reputation needs Redis (the scorer writes the keys); without it
	// the layer stays nil and simply contributes nothing.
	var (
		behaviourTracker behaviour.Tracker = behaviour.NewMemory()
		ja4Tracker       ja4.Tracker       = ja4.NewMemory()
		repClient        *reputation.Client
	)
	if rdb != nil {
		behaviourTracker = behaviour.NewRedis(rdb)
		ja4Tracker = ja4.NewRedis(rdb)
		repClient = reputation.New(reputation.NewRedisKV(rdb))
	}

	srv := &api.Server{
		JWTSecret:  []byte(jwtSecret),
		Tables:     store,
		Policies:   policy.NewProvider(controlURL, internalToken),
		Keys:       license.NewKeyValidator(controlURL, internalToken),
		Limiter:    limiter,
		Sink:       sink,
		Ledger:     ledger,
		Meter:      meter,
		Behaviour:  behaviourTracker,
		JA4:        ja4Tracker,
		Reputation: repClient,
	}
	if !wbaDisabled {
		srv.WBA = wba.NewService(store.Current, wbaExtra)
	}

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
	sink.Close()
	ledger.Close()
	flushCtx, cancel2 := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel2()
	meter.Flush(flushCtx)
	if err := shutdownTracing(flushCtx); err != nil {
		slog.Warn("telemetry: flush on shutdown failed", "err", err)
	}
	slog.Info("bye")
}
