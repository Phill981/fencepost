// Package heartbeat tells the control plane when each site's SDK last made
// an authenticated call (decide, events, tables), so the dashboard can tell
// a connected installation from a stale one. Seen is a map write on the hot
// path; Run flushes the latest time per site to
// POST {CONTROL_URL}/internal/v1/heartbeats about once a minute.
package heartbeat

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"strings"
	"sync"
	"time"
)

// DefaultInterval is the flush interval: well inside the dashboard's
// 10-minute staleness threshold.
const DefaultInterval = time.Minute

// maxSites bounds the pending map; a site past it waits for the next flush.
const maxSites = 100_000

// Reporter collects and flushes heartbeats. A nil *Reporter does nothing.
type Reporter struct {
	url    string
	token  string
	client *http.Client
	now    func() time.Time

	mu      sync.Mutex
	pending map[string]time.Time
}

// New builds a Reporter; it returns nil (heartbeats off) without a control URL.
func New(controlURL, internalToken string) *Reporter {
	controlURL = strings.TrimRight(controlURL, "/")
	if controlURL == "" {
		return nil
	}
	return &Reporter{
		url:     controlURL + "/internal/v1/heartbeats",
		token:   internalToken,
		client:  &http.Client{Timeout: 5 * time.Second},
		now:     time.Now,
		pending: map[string]time.Time{},
	}
}

// Seen records an authenticated SDK call for site.
func (r *Reporter) Seen(site string) {
	if r == nil || site == "" {
		return
	}
	now := r.now()
	r.mu.Lock()
	if _, ok := r.pending[site]; ok || len(r.pending) < maxSites {
		r.pending[site] = now
	}
	r.mu.Unlock()
}

type entry struct {
	SiteID string    `json:"site_id"`
	SeenAt time.Time `json:"seen_at"`
}

// Flush sends what was seen since the last flush. On failure the entries go
// back into the pending map (a newer time for the same site wins).
func (r *Reporter) Flush(ctx context.Context) error {
	if r == nil {
		return nil
	}
	r.mu.Lock()
	batch := r.pending
	r.pending = map[string]time.Time{}
	r.mu.Unlock()
	if len(batch) == 0 {
		return nil
	}
	err := r.send(ctx, batch)
	if err != nil {
		r.mu.Lock()
		for site, at := range batch {
			if cur, ok := r.pending[site]; !ok || at.After(cur) {
				r.pending[site] = at
			}
		}
		r.mu.Unlock()
	}
	return err
}

func (r *Reporter) send(ctx context.Context, batch map[string]time.Time) error {
	sites := make([]entry, 0, len(batch))
	for site, at := range batch {
		sites = append(sites, entry{SiteID: site, SeenAt: at.UTC().Truncate(time.Second)})
	}
	body, err := json.Marshal(map[string][]entry{"sites": sites})
	if err != nil {
		return err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, r.url, bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Internal-Token", r.token)
	resp, err := r.client.Do(req)
	if err != nil {
		return err
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("heartbeat: control answered %d", resp.StatusCode)
	}
	return nil
}

// Run flushes every interval until ctx ends, then once more (bounded).
func (r *Reporter) Run(ctx context.Context, interval time.Duration) {
	if r == nil {
		return
	}
	if interval <= 0 {
		interval = DefaultInterval
	}
	t := time.NewTicker(interval)
	defer t.Stop()
	failing := false
	for {
		select {
		case <-ctx.Done():
			final, cancel := context.WithTimeout(context.Background(), 3*time.Second)
			_ = r.Flush(final)
			cancel()
			return
		case <-t.C:
			err := r.Flush(ctx)
			// Log transitions only: a control plane outage must not flood the log.
			if err != nil && !failing {
				slog.Warn("heartbeat: flush failed", "err", err)
			} else if err == nil && failing {
				slog.Info("heartbeat: flushing again")
			}
			failing = err != nil
		}
	}
}
