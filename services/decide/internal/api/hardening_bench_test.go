package api

import (
	"context"
	"net/netip"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

// The per-decision costs the security hardening added to the hot path.
func BenchmarkHardeningHotPathAdditions(b *testing.B) {
	sink := events.NewSink("")
	b.Cleanup(sink.Close)
	s := &Server{Sink: sink}
	rev := license.NewRevocations("http://127.0.0.1:1", "t")
	rev.MarkValid("kh")
	ip := netip.MustParseAddr("198.51.100.7")
	res := score.Result{Score: 70}
	ctx := context.Background()
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		_ = routePath("/blog/post-1?utm=x")
		_ = ja4.RotationKey("site_a", ip, chromeJA4)
		_ = rev.Revoked("kh")
		s.recordEvidence(ctx, "site_a", ip, chromeJA4, res, "block", 0)
	}
}
