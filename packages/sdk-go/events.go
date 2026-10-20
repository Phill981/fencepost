package fencepost

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"sync"
	"sync/atomic"
	"time"
)

const (
	eventQueueSize     = 1000
	eventMaxBatch      = 50
	eventFlushDefault  = 5 * time.Second
	eventAllowSampling = 10
	eventPostTimeout   = 5 * time.Second
)

// Event is one reported request (POST /v1/events, as {"events":[...]}).
type Event struct {
	RID     string  `json:"rid"`
	TS      int64   `json:"ts"` // unix milliseconds
	Site    string  `json:"site,omitempty"`
	IP      string  `json:"ip"`
	UA      string  `json:"ua"`
	Path    string  `json:"path"`
	Method  string  `json:"method"`
	Verdict Verdict `json:"verdict"`
	Source  Source  `json:"source"`
	Mode    string  `json:"mode"`
	Family  string  `json:"family,omitempty"`
	Score   int     `json:"score,omitempty"`
	Flagged bool    `json:"flagged,omitempty"`
	// Charged (pay-per-crawl, beta) is sent only on charge decisions: true
	// for a charged allow. Charged allows are never sampled.
	Charged *bool `json:"charged,omitempty"`
	// Verified: the operator was verified (IP range, rDNS or WBA). Always
	// sent — without it every row reads unverified in analytics.
	Verified bool `json:"verified"`
	// RefererHost is the cross-site Referer host only; never the full URL.
	RefererHost string `json:"referer_host"`
	// SampleRate is how many requests this row stands for: the sampling
	// factor for a sampled allow, 1 for everything kept unsampled.
	SampleRate uint64 `json:"sample_rate"`
}

// reporter is behaviour 5: sampled, batched, fire-and-forget reporting.
// record never blocks: a full queue drops the event.
type reporter struct {
	apiURL   string
	client   *http.Client
	jwt      func() string
	interval time.Duration
	sample   uint64

	ch       chan Event
	allowN   atomic.Uint64
	stop     chan struct{}
	done     chan struct{}
	stopOnce sync.Once

	// lastContact (shared with the Client) is stamped on every batch sent.
	lastContact *atomic.Int64
}

func newReporter(apiURL string, client *http.Client, jwt func() string, interval time.Duration) *reporter {
	if interval <= 0 {
		interval = eventFlushDefault
	}
	r := &reporter{
		apiURL: apiURL, client: client, jwt: jwt, interval: interval,
		sample: eventAllowSampling,
		ch:     make(chan Event, eventQueueSize),
		stop:   make(chan struct{}),
		done:   make(chan struct{}),
	}
	go r.loop()
	return r
}

// record queues an event. Allows are sampled 1-in-10 (the 1st, 11th, ...);
// every non-allow, every flagged allow and every charged allow is kept.
func (r *reporter) record(e Event) {
	defer func() { _ = recover() }()
	e.SampleRate = 1
	charged := e.Charged != nil && *e.Charged
	if e.Verdict == VerdictAllow && !e.Flagged && !charged && r.sample > 1 {
		if r.allowN.Add(1)%r.sample != 1 {
			return
		}
		// This kept row stands for the r.sample allows it was drawn from.
		e.SampleRate = r.sample
	}
	select {
	case <-r.stop:
	case r.ch <- e:
	default: // queue full: drop rather than block the request
	}
}

func (r *reporter) loop() {
	defer close(r.done)
	defer func() { _ = recover() }() // a background goroutine must never crash the app
	t := time.NewTicker(r.interval)
	defer t.Stop()
	batch := make([]Event, 0, eventMaxBatch)
	flush := func() {
		if len(batch) == 0 {
			return
		}
		out := batch
		batch = make([]Event, 0, eventMaxBatch)
		r.post(out)
	}
	for {
		select {
		case e := <-r.ch:
			batch = append(batch, e)
			if len(batch) >= eventMaxBatch {
				flush()
			}
		case <-t.C:
			flush()
		case <-r.stop:
			for {
				select {
				case e := <-r.ch:
					batch = append(batch, e)
					if len(batch) >= eventMaxBatch {
						flush()
					}
				default:
					flush()
					return
				}
			}
		}
	}
}

// post sends one batch; any failure drops it.
func (r *reporter) post(batch []Event) {
	defer func() { _ = recover() }()
	jwt := r.jwt()
	if jwt == "" {
		return // no license: drop silently
	}
	body, err := json.Marshal(map[string][]Event{"events": batch})
	if err != nil {
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), eventPostTimeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, r.apiURL+"/v1/events", bytes.NewReader(body))
	if err != nil {
		return
	}
	req.Header.Set("Authorization", "Bearer "+jwt)
	req.Header.Set("Content-Type", "application/json")
	if r.lastContact != nil {
		r.lastContact.Store(time.Now().UnixNano())
	}
	res, err := r.client.Do(req)
	if err != nil {
		return
	}
	_, _ = io.Copy(io.Discard, io.LimitReader(res.Body, 4096))
	res.Body.Close()
}

// close flushes what is queued, waiting at most wait.
func (r *reporter) close(wait time.Duration) {
	r.stopOnce.Do(func() { close(r.stop) })
	select {
	case <-r.done:
	case <-time.After(wait):
	}
}
