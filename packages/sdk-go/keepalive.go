package fencepost

import (
	"context"
	"io"
	"math/rand/v2"
	"net/http"
	"sync/atomic"
	"time"
)

const (
	// KeepAliveInterval is how often an idle Client tells decide it is
	// still installed (each wait ±10 %).
	KeepAliveInterval = 5 * time.Minute
	keepAliveTimeout  = 5 * time.Second
	keepAliveJitter   = 0.1
)

// keepAliveUnavailable says why no background goroutine can run between
// requests here (a frozen serverless function), or "".
func keepAliveUnavailable(getenv func(string) string) string {
	if getenv("AWS_LAMBDA_FUNCTION_NAME") != "" || getenv("FUNCTION_TARGET") != "" {
		return "serverless function: frozen between invocations; the site reports while it serves traffic"
	}
	return ""
}

// keepAlive: without traffic the SDK makes no authenticated call, so the
// dashboard would show an idle site as stale. About every 5 minutes, and only
// when no decide call or event batch went out in that time, POST
// /v1/heartbeat with the license jwt. A goroutine never keeps a Go program
// alive; every failure is silent.
type keepAlive struct {
	apiURL   string
	client   *http.Client
	jwt      func() string
	interval time.Duration
	timeout  time.Duration
	// lastContact is the unix nano time of the last authenticated call.
	lastContact *atomic.Int64

	sent   atomic.Int64
	failed atomic.Int64
}

func (k *keepAlive) run(stop <-chan struct{}) {
	defer func() { _ = recover() }()
	for {
		wait := time.Duration(float64(k.interval) * (1 - keepAliveJitter + rand.Float64()*2*keepAliveJitter))
		t := time.NewTimer(wait)
		select {
		case <-stop:
			t.Stop()
			return
		case <-t.C:
			k.tick(stop)
		}
	}
}

// tick sends one keep-alive if one is due.
func (k *keepAlive) tick(stop <-chan struct{}) {
	defer func() { _ = recover() }()
	jwt := k.jwt()
	if jwt == "" {
		return // no license yet (or 402): the license retry handles that
	}
	if last := k.lastContact.Load(); last != 0 &&
		time.Since(time.Unix(0, last)) < time.Duration(float64(k.interval)*(1-keepAliveJitter)) {
		return
	}
	timeout := k.timeout
	if timeout <= 0 {
		timeout = keepAliveTimeout
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	go func() {
		select {
		case <-stop:
			cancel()
		case <-ctx.Done():
		}
	}()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, k.apiURL+"/v1/heartbeat", nil)
	if err != nil {
		return
	}
	req.Header.Set("Authorization", "Bearer "+jwt)
	k.sent.Add(1)
	res, err := k.client.Do(req)
	if err != nil {
		k.failed.Add(1)
		return
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(res.Body, 4096))
	res.Body.Close()
	if res.StatusCode < 200 || res.StatusCode > 299 {
		k.failed.Add(1)
	}
}
