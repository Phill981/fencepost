package api

import (
	"context"
	"net/netip"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/h2fp"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelog"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

// DefaultStoreTimeout is the store budget of one decision (Server.StoreTimeout,
// env REDIS_HOT_PATH_TIMEOUT). The SDKs give up on decide after a 25 ms hard
// timeout including the network, and decide's own target is p99 < 10 ms
// (build plan §6). A healthy same-PoP Redis needs two round trips per
// decision (rate counter, then the late layers in parallel), well under
// 2 ms; 10 ms leaves a wide margin for that while a stalled Redis still
// yields decide's degraded answer before the SDK falls back to its own.
const DefaultStoreTimeout = 10 * time.Millisecond

func (s *Server) storeTimeout() time.Duration {
	if s.StoreTimeout > 0 {
		return s.StoreTimeout
	}
	return DefaultStoreTimeout
}

// The late detectors, in the order their signals are applied. The order is
// the sequential order of the original pipeline, so evidence trails do not
// depend on which store answered first.
const (
	slotBehaviour = iota
	slotJA4
	slotH2
	slotRepIP
	slotRepJA4
	lateSlots
)

var (
	slotNames = [lateSlots]string{"behaviour", "ja4", "h2fp", "reputation_ip", "reputation_ja4"}
	// Log keys, built once so the hot path never concatenates them.
	timeoutKeys, panicKeys [lateSlots]string
)

func init() {
	for i, n := range slotNames {
		timeoutKeys[i] = "late:" + n + ":timeout"
		panicKeys[i] = "late:" + n + ":panic"
	}
}

type lateJob struct {
	run func(context.Context) []score.Signal
	// inline: the detector never leaves the process (in-memory trackers), so
	// it runs on the request goroutine; a goroutine only pays off for a
	// network round trip.
	inline bool
}

// inProcess reports whether a tracker is one of the in-memory ones.
func inProcess(t any) bool {
	switch t.(type) {
	case *behaviour.Memory, *ja4.Memory:
		return true
	}
	return false
}

type lateResult struct {
	slot int
	sigs []score.Signal
}

// lateSignals gathers the layer 4-5 evidence: behavioural heuristics, JA4
// fingerprint patterns, the HTTP/2 fingerprint and shared reputation. The
// lookups are independent, so they run concurrently, each bounded by ctx
// (the decision's store budget). Each detector is optional; one that errors,
// panics or misses the deadline contributes no signal, so this never fails
// the request.
func (s *Server) lateSignals(
	ctx context.Context, site string, ip netip.Addr, req *DecideRequest, pol *policy.Policy,
) []score.Signal {
	var jobs [lateSlots]lateJob
	if s.Behaviour != nil && ip.IsValid() {
		key, path := site+":"+ip.String(), routePath(req.Path)
		jobs[slotBehaviour] = lateJob{inline: inProcess(s.Behaviour), run: func(ctx context.Context) []score.Signal {
			return s.Behaviour.Observe(ctx, key, path, pol.Honeypots)
		}}
	}
	ja4OK := ja4.Valid(req.JA4) // a malformed or oversized ja4 is ignored everywhere
	if s.JA4 != nil && ja4OK {
		jobs[slotJA4] = lateJob{inline: inProcess(s.JA4), run: func(ctx context.Context) []score.Signal {
			var st ja4.Stats
			if key := ja4.RotationKey(site, ip, req.JA4); key != "" {
				st = s.JA4.Observe(ctx, key, req.UA)
			}
			return ja4.Signals(req.JA4, st)
		}}
	}
	// Layer 4d: HTTP/2 fingerprint; reuses the JA4 tracker for the
	// UA-rotation counter (nil tracker → no rotation signal).
	if req.H2 != "" {
		jobs[slotH2] = lateJob{inline: s.JA4 == nil || inProcess(s.JA4), run: func(ctx context.Context) []score.Signal {
			return h2fp.Evaluate(ctx, s.JA4, site, ip, req.H2, req.UA)
		}}
	}
	if rep := s.reputationFor(ctx); rep != nil {
		jobs[slotRepIP] = lateJob{run: func(ctx context.Context) []score.Signal { return rep.IPSignals(ctx, ip) }}
		if ja4OK {
			jobs[slotRepJA4] = lateJob{run: func(ctx context.Context) []score.Signal { return rep.JA4Signals(ctx, req.JA4) }}
		}
	}
	return gather(ctx, &jobs)
}

// gather runs the jobs and concatenates their signals in slot order. Remote
// jobs run concurrently; inline jobs run on this goroutine meanwhile. It
// returns when every job has answered or ctx is done, whichever is first; a
// remote job still running then is abandoned (its result is discarded, and
// the buffered channel lets it finish without blocking).
func gather(ctx context.Context, jobs *[lateSlots]lateJob) []score.Signal {
	var done [lateSlots]bool
	var got [lateSlots][]score.Signal
	remote := 0
	for _, j := range jobs {
		if j.run != nil && !j.inline {
			remote++
		}
	}
	if ctx.Err() == nil {
		var results chan lateResult
		if remote > 0 {
			results = make(chan lateResult, remote)
			for i, j := range jobs {
				if j.run != nil && !j.inline {
					go func() { results <- runLate(ctx, i, j.run) }()
				}
			}
		}
		for i, j := range jobs {
			if j.run != nil && j.inline {
				done[i], got[i] = true, runLate(ctx, i, j.run).sigs
			}
		}
	wait:
		for received := 0; received < remote; received++ {
			select {
			case r := <-results:
				done[r.slot], got[r.slot] = true, r.sigs
			case <-ctx.Done():
				// Take whatever already arrived; only the rest is late.
				for ; received < remote; received++ {
					select {
					case r := <-results:
						done[r.slot], got[r.slot] = true, r.sigs
					default:
						break wait
					}
				}
			}
		}
	}

	total := 0
	for i, j := range jobs {
		if j.run != nil && !done[i] {
			ratelog.Warn(timeoutKeys[i], "decide: detector missed the store deadline, no signal",
				"detector", slotNames[i], "err", context.Cause(ctx))
		}
		total += len(got[i])
	}
	if total == 0 {
		return nil
	}
	sigs := make([]score.Signal, 0, total)
	for _, g := range got {
		sigs = append(sigs, g...)
	}
	return sigs
}

// runLate runs one detector. A panic is logged (rate-limited) and becomes
// "no signal" instead of reaching the handler's fail-open recover and losing
// every other detector's evidence.
func runLate(ctx context.Context, slot int, run func(context.Context) []score.Signal) (r lateResult) {
	r.slot = slot
	defer func() {
		if rec := recover(); rec != nil {
			ratelog.Warn(panicKeys[slot], "decide: detector panicked, no signal",
				"detector", slotNames[slot], "panic", rec)
			r.sigs = nil
		}
	}()
	r.sigs = run(ctx)
	return r
}
