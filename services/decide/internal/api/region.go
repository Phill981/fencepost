package api

import (
	"context"

	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
)

// Data residency on the request path.
//
// The data region of a request is the region claim of the license JWT that
// authenticated it (license.Claims.DataRegion: control plane Site.data_region,
// "eu" for tokens minted before regions existed). Event and crawl_ledger
// batches are pushed with it (events.Sink.PushRegion stores them in that
// region or drops them) and shared reputation is read only from that
// region's store.

// regionOf is the data region of the authenticated site ("eu" when the
// context carries no claims, e.g. a unit test calling a helper directly).
func regionOf(ctx context.Context) string {
	return claimsFrom(ctx).DataRegion()
}

// reputationFor picks the shared-reputation store of the request's region.
// With Reputations set, a region without an entry has no reputation layer
// (nil): its lookups never go to another region's store, because the lookup
// key itself (the visitor's IP prefix) is personal data. Without it, the
// single Reputation client is the default region's store.
func (s *Server) reputationFor(ctx context.Context) *reputation.Client {
	region := regionOf(ctx)
	if s.Reputations != nil {
		return s.Reputations[region]
	}
	if region == license.DefaultRegion {
		return s.Reputation
	}
	return nil
}
