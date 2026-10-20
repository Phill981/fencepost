package fencepost

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math/rand/v2"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"
)

const (
	licenseRefreshDefault = 6 * time.Hour
	jwtFallbackTTL        = 24 * time.Hour
	warnInterval          = time.Hour
	licenseFetchTimeout   = 10 * time.Second
	// While no license was obtained yet: retry after 5 s, doubling, at most
	// 5 min apart, each wait ±20 % (the same schedule in every SDK).
	licenseRetryDefault = 5 * time.Second
	licenseRetryMax     = 5 * time.Minute
	maxTablesBytes      = 16 << 20
)

type licenseState struct {
	jwt       string
	tables    *compiledTables
	policy    *Policy
	expiresAt time.Time
}

// licenseManager is behaviour 6: GET /v1/license on start and every 6 h.
// 402 turns the SDK into a no-op (warned once per hour); an unreachable API
// keeps the cached jwt+tables until the jwt expires, then no-op.
type licenseManager struct {
	key     string
	apiURL  string
	client  *http.Client
	now     func() time.Time
	logf    func(format string, args ...any)
	refresh time.Duration
	// retryBase is the first bootstrap retry delay (0 = licenseRetryDefault).
	retryBase time.Duration

	mu              sync.RWMutex
	state           *licenseState
	paymentRequired bool

	warnMu   sync.Mutex
	lastWarn time.Time

	ready     chan struct{}
	readyOnce sync.Once
}

func decodeJWTExpiry(jwt string) (time.Time, bool) {
	parts := strings.Split(jwt, ".")
	if len(parts) < 2 {
		return time.Time{}, false
	}
	raw, err := base64.RawURLEncoding.DecodeString(strings.TrimRight(parts[1], "="))
	if err != nil {
		return time.Time{}, false
	}
	var claims struct {
		Exp *float64 `json:"exp"`
	}
	if json.Unmarshal(raw, &claims) != nil || claims.Exp == nil {
		return time.Time{}, false
	}
	return time.Unix(int64(*claims.Exp), 0), true
}

// run fetches once, marks ready, then refreshes on the interval until stop.
// While there is no license at all (and no 402) it retries with a capped
// backoff instead of waiting for the 6 h refresh.
func (m *licenseManager) run(stop <-chan struct{}) {
	defer func() { _ = recover() }()
	defer m.markReady()
	m.refreshOnce(stop)
	m.markReady()
	attempt := 0
	for {
		wait := m.refresh
		if m.needsBootstrap() {
			wait = m.retryDelay(attempt)
			attempt++
		} else {
			attempt = 0
		}
		t := time.NewTimer(wait)
		select {
		case <-stop:
			t.Stop()
			return
		case <-t.C:
			m.refreshOnce(stop)
		}
	}
}

func (m *licenseManager) needsBootstrap() bool {
	m.mu.RLock()
	defer m.mu.RUnlock()
	return m.state == nil && !m.paymentRequired
}

// retryDelay is the wait before bootstrap retry attempt (0-based): capped
// doubling with ±20 % jitter.
func (m *licenseManager) retryDelay(attempt int) time.Duration {
	base := m.retryBase
	if base <= 0 {
		base = licenseRetryDefault
	}
	d := base << min(attempt, 30)
	if d <= 0 || d > licenseRetryMax {
		d = max(licenseRetryMax, base)
	}
	return time.Duration(float64(d) * (0.8 + rand.Float64()*0.4))
}

func (m *licenseManager) markReady() { m.readyOnce.Do(func() { close(m.ready) }) }

func (m *licenseManager) refreshOnce(stop <-chan struct{}) {
	defer func() { _ = recover() }()
	ctx, cancel := context.WithTimeout(context.Background(), licenseFetchTimeout)
	defer cancel()
	go func() {
		select {
		case <-stop:
			cancel()
		case <-ctx.Done():
		}
	}()
	if err := m.fetch(ctx); err != nil {
		m.logf("[fencepost] license refresh failed: %v (keeping cached license)", err)
	}
}

func (m *licenseManager) fetch(ctx context.Context) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, m.apiURL+"/v1/license", nil)
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+m.key)
	res, err := m.client.Do(req)
	if err != nil {
		return err
	}
	defer res.Body.Close()
	if res.StatusCode == http.StatusPaymentRequired {
		_, _ = io.Copy(io.Discard, io.LimitReader(res.Body, 4096))
		m.mu.Lock()
		m.paymentRequired = true
		m.mu.Unlock()
		m.warn("license check returned 402 (payment required); SDK is now a no-op (fail-open)")
		return nil
	}
	if res.StatusCode < 200 || res.StatusCode > 299 {
		_, _ = io.Copy(io.Discard, io.LimitReader(res.Body, 4096))
		return fmt.Errorf("license fetch: HTTP %d", res.StatusCode)
	}
	var body struct {
		JWT    string          `json:"jwt"`
		Tables json.RawMessage `json:"tables"`
		Policy *Policy         `json:"policy"`
	}
	if err := json.NewDecoder(io.LimitReader(res.Body, maxTablesBytes)).Decode(&body); err != nil {
		return err
	}
	if body.JWT == "" {
		return errors.New("license response missing jwt")
	}

	var tables *compiledTables
	trimmed := bytes.TrimSpace(body.Tables)
	switch {
	case len(trimmed) > 0 && trimmed[0] == '"':
		var version string
		if json.Unmarshal(trimmed, &version) == nil && version != "" {
			tables = m.fetchTables(ctx, version, body.JWT)
		}
	case len(trimmed) > 0 && trimmed[0] == '{':
		var t Tables
		if json.Unmarshal(trimmed, &t) == nil {
			tables = compileTables(&t)
		}
	}

	exp, ok := decodeJWTExpiry(body.JWT)
	if !ok {
		exp = m.now().Add(jwtFallbackTTL)
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	if tables == nil && m.state != nil {
		tables = m.state.tables
	}
	m.paymentRequired = false
	m.state = &licenseState{jwt: body.JWT, tables: tables, policy: body.Policy, expiresAt: exp}
	return nil
}

func (m *licenseManager) fetchTables(ctx context.Context, version, jwt string) *compiledTables {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet,
		m.apiURL+"/v1/tables/"+url.PathEscape(version), nil)
	if err != nil {
		return nil
	}
	req.Header.Set("Authorization", "Bearer "+jwt)
	// Go's transport asks for gzip itself and decompresses transparently.
	res, err := m.client.Do(req)
	if err != nil {
		return nil
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return nil
	}
	var t Tables
	if json.NewDecoder(io.LimitReader(res.Body, maxTablesBytes)).Decode(&t) != nil {
		return nil
	}
	return compileTables(&t)
}

// jwt returns the current license jwt, or "" when the SDK must no-op.
func (m *licenseManager) jwt() string {
	m.mu.RLock()
	pay, st := m.paymentRequired, m.state
	m.mu.RUnlock()
	if pay {
		m.warn("license is 402 (payment required); requests pass through unfiltered")
		return ""
	}
	if st == nil {
		return ""
	}
	if !m.now().Before(st.expiresAt) {
		m.warn("cached license jwt expired and the API is unreachable; requests pass through unfiltered")
		return ""
	}
	return st.jwt
}

func (m *licenseManager) snapshot() (*compiledTables, *Policy) {
	m.mu.RLock()
	defer m.mu.RUnlock()
	if m.state == nil {
		return nil, nil
	}
	return m.state.tables, m.state.policy
}

func (m *licenseManager) warn(msg string) {
	m.warnMu.Lock()
	now := m.now()
	if !m.lastWarn.IsZero() && now.Sub(m.lastWarn) < warnInterval {
		m.warnMu.Unlock()
		return
	}
	m.lastWarn = now
	m.warnMu.Unlock()
	func() {
		defer func() { _ = recover() }()
		m.logf("[fencepost] %s", msg)
	}()
}
