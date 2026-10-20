package main

import (
	"fmt"
	"io"
	"slices"
	"time"
)

// sample is one finished request. Latency is measured from the request's
// scheduled send time (open-loop, so a stalled server or a saturated client
// shows up as latency instead of silently lowering the rate).
type sample struct {
	at      time.Duration // scheduled time, relative to the step start
	latency time.Duration
	class   uint8
	outcome uint8
}

const (
	outOK        uint8 = iota
	outFailOpen        // 200 with reason "error:…" (decide's own fail-open)
	outHTTP            // non-200
	outTransport       // connection error / client timeout
)

// Result summarises one step.
type Result struct {
	Name        string             `json:"name"`
	TargetRPS   int                `json:"target_rps"`
	Duration    float64            `json:"duration_s"`
	Sent        int                `json:"sent"`
	Dropped     int                `json:"dropped_client_saturated"`
	AchievedRPS float64            `json:"achieved_rps"`
	P50         float64            `json:"p50_ms"`
	P95         float64            `json:"p95_ms"`
	P99         float64            `json:"p99_ms"`
	P999        float64            `json:"p999_ms"`
	Max         float64            `json:"max_ms"`
	OverBudget  float64            `json:"over_25ms_pct"`
	ErrorRate   float64            `json:"error_pct"`
	FailOpen    float64            `json:"decide_fail_open_pct"`
	PerClass    map[string]float64 `json:"p99_ms_by_class"`
	Verdicts    map[string]int     `json:"verdicts"`
	// BreakerTrips is how often the Redis breaker opened during the step.
	BreakerTrips int64    `json:"breaker_trips"`
	Timeline     []Bucket `json:"timeline,omitempty"`
}

// Bucket is one timeline window.
type Bucket struct {
	Second int     `json:"t"`
	N      int     `json:"n"`
	P50    float64 `json:"p50_ms"`
	P99    float64 `json:"p99_ms"`
	Max    float64 `json:"max_ms"`
	Errors int     `json:"errors"`
	Note   string  `json:"note,omitempty"`
}

func ms(d time.Duration) float64 { return float64(d.Microseconds()) / 1000 }

func pct(sorted []time.Duration, p float64) time.Duration {
	if len(sorted) == 0 {
		return 0
	}
	i := int(float64(len(sorted)-1) * p)
	return sorted[i]
}

func summarize(name string, rate int, dur time.Duration, samples []sample, dropped int,
	verdicts map[string]int, window time.Duration) Result {
	r := Result{Name: name, TargetRPS: rate, Duration: dur.Seconds(), Sent: len(samples), Dropped: dropped,
		PerClass: map[string]float64{}, Verdicts: verdicts}
	if len(samples) == 0 {
		return r
	}
	all := make([]time.Duration, 0, len(samples))
	byClass := make([][]time.Duration, len(classes))
	var over, errs, fo int
	for _, s := range samples {
		all = append(all, s.latency)
		byClass[s.class] = append(byClass[s.class], s.latency)
		if s.latency > 25*time.Millisecond {
			over++
		}
		switch s.outcome {
		case outHTTP, outTransport:
			errs++
		case outFailOpen:
			fo++
		}
	}
	slices.Sort(all)
	r.AchievedRPS = float64(len(samples)) / dur.Seconds()
	r.P50, r.P95, r.P99, r.P999 = ms(pct(all, .5)), ms(pct(all, .95)), ms(pct(all, .99)), ms(pct(all, .999))
	r.Max = ms(all[len(all)-1])
	n := float64(len(samples) + dropped)
	r.OverBudget = 100 * float64(over) / float64(len(samples))
	r.ErrorRate = 100 * float64(errs+dropped) / n
	r.FailOpen = 100 * float64(fo) / float64(len(samples))
	for i, c := range byClass {
		if len(c) == 0 {
			continue
		}
		slices.Sort(c)
		r.PerClass[classes[i]] = ms(pct(c, .99))
	}
	if window > 0 {
		buckets := map[int][]sample{}
		maxB := 0
		for _, s := range samples {
			b := int(s.at / window)
			buckets[b] = append(buckets[b], s)
			maxB = max(maxB, b)
		}
		for b := 0; b <= maxB; b++ {
			ss := buckets[b]
			lat := make([]time.Duration, 0, len(ss))
			e := 0
			for _, s := range ss {
				lat = append(lat, s.latency)
				if s.outcome == outHTTP || s.outcome == outTransport {
					e++
				}
			}
			slices.Sort(lat)
			bk := Bucket{Second: int(time.Duration(b) * window / time.Second), N: len(ss), Errors: e}
			if len(lat) > 0 {
				bk.P50, bk.P99, bk.Max = ms(pct(lat, .5)), ms(pct(lat, .99)), ms(lat[len(lat)-1])
			}
			r.Timeline = append(r.Timeline, bk)
		}
	}
	return r
}

func printTable(w io.Writer, results []Result) {
	fmt.Fprintln(w, "| step | target rps | achieved rps | p50 ms | p95 ms | p99 ms | p99.9 ms | max ms | > 25 ms | errors | decide fail-open |")
	fmt.Fprintln(w, "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
	for _, r := range results {
		fmt.Fprintf(w, "| %s | %d | %.0f | %.2f | %.2f | %.2f | %.2f | %.1f | %.3f %% | %.3f %% | %.3f %% |\n",
			r.Name, r.TargetRPS, r.AchievedRPS, r.P50, r.P95, r.P99, r.P999, r.Max, r.OverBudget, r.ErrorRate, r.FailOpen)
	}
}

func printTimeline(w io.Writer, r Result) {
	if len(r.Timeline) == 0 {
		return
	}
	fmt.Fprintf(w, "\ntimeline of %s (%d rps):\n\n", r.Name, r.TargetRPS)
	fmt.Fprintln(w, "| t (s) | requests | p50 ms | p99 ms | max ms | errors | event |")
	fmt.Fprintln(w, "| ---: | ---: | ---: | ---: | ---: | ---: | --- |")
	for _, b := range r.Timeline {
		fmt.Fprintf(w, "| %d | %d | %.2f | %.2f | %.1f | %d | %s |\n", b.Second, b.N, b.P50, b.P99, b.Max, b.Errors, b.Note)
	}
}
