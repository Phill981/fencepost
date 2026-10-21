package license

import (
	"context"
	"encoding/json"
	"log/slog"
	"net/http"
	"sync"
	"time"
)

// Revocations makes license JWTs revocable before they expire (TTL 24 h).
//
// Every token carries the hash of the secret key it was issued for (claim
// "kh", the same SHA-256 hex the control plane stores keys under). Decide
// re-checks each hash it sees against the control plane's entitlements
// endpoint (X-Fencepost-Key-Hash) at most every RecheckEvery, in the
// background, and refuses the token (401) once the key is unknown, expired
// (revoked, or rotated past its overlap) or its site suspended. The SDK then
// asks GET /v1/license with its key and gets the same answer there.
//
// The request path only reads a map: a hash seen for the first time, or
// whose last check is older than RecheckEvery, schedules a check and is
// served meanwhile. A control plane that cannot be reached leaves the last
// known state in place (fail open), so revocation latency is RecheckEvery
// plus however long the control plane is down.
type Revocations struct {
	controlURL    string
	internalToken string
	client        *http.Client
	recheck       time.Duration
	now           func() time.Time
	sem           chan struct{}

	mu sync.RWMutex
	m  map[string]*revState
}

type revState struct {
	revoked bool
	checked time.Time
	pending bool
}

// RecheckEvery is how stale a key hash's revocation state may get.
const RecheckEvery = 5 * time.Minute

// maxTracked bounds the tracked hashes. Only validly signed tokens add one,
// so the set is bounded by the real keys anyway; this is a backstop.
const maxTracked = 100_000

// NewRevocations builds a checker. Empty controlURL (dev mode) → nil, which
// never revokes anything.
func NewRevocations(controlURL, internalToken string) *Revocations {
	v := NewKeyValidator(controlURL, internalToken)
	if v.controlURL == "" {
		return nil
	}
	return &Revocations{
		controlURL: v.controlURL, internalToken: internalToken,
		client: &http.Client{Timeout: 5 * time.Second}, recheck: RecheckEvery,
		now: time.Now, sem: make(chan struct{}, 4), m: map[string]*revState{},
	}
}

// MarkValid records a key hash that was just validated with its key (a
// fresh license), so it is not re-checked for another RecheckEvery.
func (r *Revocations) MarkValid(kh string) {
	if r == nil || kh == "" {
		return
	}
	r.mu.Lock()
	r.room()
	r.m[kh] = &revState{checked: r.now()}
	r.mu.Unlock()
}

// Revoked reports whether tokens for this key hash must be refused. It never
// blocks on the network; an unknown or stale hash schedules a re-check.
func (r *Revocations) Revoked(kh string) bool {
	if r == nil || kh == "" {
		return false
	}
	now := r.now()
	r.mu.RLock()
	st := r.m[kh]
	if st != nil && (st.pending || now.Sub(st.checked) < r.recheck) {
		revoked := st.revoked
		r.mu.RUnlock()
		return revoked
	}
	r.mu.RUnlock()

	r.mu.Lock()
	st = r.m[kh]
	if st == nil {
		r.room()
		st = &revState{}
		r.m[kh] = st
	}
	revoked := st.revoked
	start := !st.pending && now.Sub(st.checked) >= r.recheck
	if start {
		st.pending = true
	}
	r.mu.Unlock()
	if start {
		go r.check(kh)
	}
	return revoked
}

// room drops unrevoked entries when the map is full (they are re-checked on
// their next use). Caller holds the write lock.
func (r *Revocations) room() {
	if len(r.m) < maxTracked {
		return
	}
	for k, st := range r.m {
		if !st.revoked && !st.pending {
			delete(r.m, k)
		}
	}
}

func (r *Revocations) check(kh string) {
	r.sem <- struct{}{}
	defer func() { <-r.sem }()
	revoked, known := r.fetch(kh)
	r.mu.Lock()
	defer r.mu.Unlock()
	st := r.m[kh]
	if st == nil {
		st = &revState{}
		r.m[kh] = st
	}
	st.pending, st.checked = false, r.now()
	if known {
		if revoked && !st.revoked {
			slog.Info("license: key revoked or site suspended, refusing its tokens", "kh", kh[:min(12, len(kh))])
		}
		st.revoked = revoked
	}
}

// fetch asks the control plane about a key hash. known=false: no answer
// (network error, 5xx, internal token rejected) — keep the last state.
func (r *Revocations) fetch(kh string) (revoked, known bool) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, r.controlURL+"/internal/v1/entitlements", nil)
	if err != nil {
		return false, false
	}
	req.Header.Set("X-Internal-Token", r.internalToken)
	req.Header.Set("X-Fencepost-Key-Hash", kh)
	resp, err := r.client.Do(req)
	if err != nil {
		return false, false
	}
	defer resp.Body.Close()
	switch resp.StatusCode {
	case http.StatusOK:
		var ent Entitlement
		if err := json.NewDecoder(resp.Body).Decode(&ent); err != nil {
			return false, false
		}
		return ent.Status != "active", true
	case http.StatusNotFound, http.StatusPaymentRequired:
		return true, true
	default:
		return false, false
	}
}

// SetClock replaces the clock (tests).
func (r *Revocations) SetClock(now func() time.Time) { r.now = now }
