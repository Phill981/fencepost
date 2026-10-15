package events

import (
	"encoding/json"
	"log/slog"
	"sort"
	"sync"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
)

// Data residency
//
// Every Sink stores for exactly one data region. A plain sink (NewSink,
// NewSinkWith, NewTableSink) is a DefaultRegion ("eu") sink, which keeps every
// existing single-store deployment working unchanged. NewRegionRouter builds
// a sink that owns one leaf sink per configured region and routes each batch
// by the region of the authenticated site (the license JWT's region claim).
//
// The one rule this file exists to enforce: a batch is written to its own
// region's store or not at all. A region with no configured sink, or a batch
// pushed at a single-region sink of another region, is DROPPED and counted
// (RegionDropped) with a rate-limited warning. It is never redirected to some
// other region, because storing an EU site's visitors in the US store (or the
// reverse) is exactly the violation residency promises to prevent.

// dropLogEvery bounds the "no sink for region" warning to one line per region
// per interval; the counter itself is exact.
const dropLogEvery = 10 * time.Second

type regionDrops struct {
	mu      sync.Mutex
	counts  map[string]int64
	lastLog map[string]time.Time
}

func (d *regionDrops) add(region, table string, n int) {
	if n == 0 {
		return
	}
	d.mu.Lock()
	if d.counts == nil {
		d.counts = map[string]int64{}
		d.lastLog = map[string]time.Time{}
	}
	d.counts[region] += int64(n)
	total := d.counts[region]
	now := time.Now()
	logIt := now.Sub(d.lastLog[region]) >= dropLogEvery
	if logIt {
		d.lastLog[region] = now
	}
	d.mu.Unlock()
	if logIt {
		slog.Warn("events: no sink configured for data region, rows dropped (never written to another region)",
			"region", region, "table", table, "batch", n, "dropped_total", total)
	}
}

func (d *regionDrops) snapshot() map[string]int64 {
	d.mu.Lock()
	defer d.mu.Unlock()
	out := make(map[string]int64, len(d.counts))
	for k, v := range d.counts {
		out[k] = v
	}
	return out
}

// NewRegionRouter builds a sink that routes each pushed batch to the leaf sink
// of its data region. Region keys are normalised; a nil leaf is ignored (the
// region stays unconfigured). The router owns the leaves: Close closes them.
func NewRegionRouter(leaves map[string]*Sink) *Sink {
	r := &Sink{regions: map[string]*Sink{}, table: "events"}
	for region, leaf := range leaves {
		if leaf == nil {
			continue
		}
		region = license.NormalizeRegion(region)
		leaf.region = region
		r.regions[region] = leaf
		r.table = leaf.table
	}
	return r
}

// Region returns the leaf sink storing for a region: the router's leaf, the
// sink itself when it is a single-region sink of that region, else nil.
func (s *Sink) Region(region string) *Sink {
	region = license.NormalizeRegion(region)
	if s.regions != nil {
		return s.regions[region]
	}
	if s.DataRegion() == region {
		return s
	}
	return nil
}

// DataRegion is the region a single-region sink stores for ("" for a router).
func (s *Sink) DataRegion() string {
	if s.regions != nil {
		return ""
	}
	return license.NormalizeRegion(s.region)
}

// Regions lists the configured regions, sorted.
func (s *Sink) Regions() []string {
	if s.regions == nil {
		return []string{s.DataRegion()}
	}
	out := make([]string, 0, len(s.regions))
	for r := range s.regions {
		out = append(out, r)
	}
	sort.Strings(out)
	return out
}

// PushRegion enqueues events of a site stored in `region` ("" means the
// default region). Rows for a region this sink cannot store are dropped and
// counted, never written elsewhere. Never blocks.
func (s *Sink) PushRegion(region string, evts []json.RawMessage) {
	region = license.NormalizeRegion(region)
	leaf := s.Region(region)
	if leaf == nil {
		s.drops.add(region, s.table, len(evts))
		return
	}
	leaf.enqueue(evts)
}

// RegionDropped is how many rows were dropped per region because that region
// has no configured sink (overflow drops are counted separately).
func (s *Sink) RegionDropped() map[string]int64 {
	return s.drops.snapshot()
}
