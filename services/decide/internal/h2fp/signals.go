package h2fp

import (
	"context"
	"fmt"
	"hash/fnv"
	"log/slog"
	"net/netip"
	"strings"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelog"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

// RotationThreshold: strictly more distinct UA strings than this, per
// site:ip:fingerprint within the JA4 tracker's 10 min window, is rotation.
const RotationThreshold = ja4.RotationThreshold

// ClaimedBrowser returns the browser family a User-Agent claims, as far as
// its HTTP/2 stack is concerned: "chrome" (all Chromium browsers),
// "firefox", "safari" (macOS Safari and every iOS browser — they all use
// WebKit's network stack), or "" when the UA does not claim a browser.
func ClaimedBrowser(ua string) string {
	l := strings.ToLower(ua)
	if !strings.HasPrefix(l, "mozilla/5.0") {
		return ""
	}
	switch {
	case strings.Contains(l, "iphone") || strings.Contains(l, "ipad") || strings.Contains(l, "ipod"):
		return "safari"
	case strings.Contains(l, "firefox/") && strings.Contains(l, "gecko/"):
		return "firefox"
	case strings.Contains(l, "chrome/") || strings.Contains(l, "chromium/") || strings.Contains(l, "edg/"):
		return "chrome"
	case strings.Contains(l, "safari/") && strings.Contains(l, "version/") && strings.Contains(l, "applewebkit/"):
		return "safari"
	}
	return ""
}

// Signals maps a parsed fingerprint, the request UA and the rotation
// counter to score signals:
//
//	browser UA + library seed            +WH2LibraryFP (partial: +WH2LibraryFPPartial)
//	browser UA + other browser's seed    +WH2BrowserMismatch
//	> RotationThreshold UAs on this fp   +WH2Rotation
//	browser UA + its own browser's seed  WH2BrowserFP (only without rotation)
//
// Anything else — no browser claim, an unknown fingerprint — is neutral.
func Signals(f Fingerprint, ua string, distinctUAs int) []score.Signal {
	var sigs []score.Signal
	rotating := distinctUAs > RotationThreshold
	if rotating {
		sigs = append(sigs, score.Signal{Weight: score.WH2Rotation, Evidence: "h2:ua_rotation"})
	}
	claimed := ClaimedBrowser(ua)
	seed := Match(f)
	if claimed == "" || seed == nil {
		return sigs
	}
	suffix := ""
	if f.Partial() {
		suffix = ":partial"
	}
	switch {
	case seed.Kind == Library:
		w := score.WH2LibraryFP
		if f.Partial() {
			w = score.WH2LibraryFPPartial
		}
		sigs = append(sigs, score.Signal{Weight: w, Evidence: "h2:library_fp:" + seed.Name + suffix})
	case seed.Family != claimed:
		sigs = append(sigs, score.Signal{
			Weight: score.WH2BrowserMismatch, Evidence: "h2:browser_mismatch:" + claimed + "/" + seed.Family + suffix,
		})
	case !rotating:
		sigs = append(sigs, score.Signal{Weight: score.WH2BrowserFP, Evidence: "h2:browser_fp:" + seed.Family + suffix})
	}
	return sigs
}

// Evaluate is the decide hot-path entry: parse raw, count it on the shared
// fingerprint tracker (optional; the JA4 tracker is reused under an "h2:"
// key), and return the signals. Never fails: an empty or malformed value, a
// tracker error or a panic all yield no signals.
func Evaluate(ctx context.Context, t ja4.Tracker, site string, ip netip.Addr, raw, ua string) (sigs []score.Signal) {
	if raw == "" {
		return nil
	}
	defer func() {
		if rec := recover(); rec != nil {
			ratelog.Warn("h2fp:panic", "h2fp: panic, failing open", "panic", rec)
			sigs = nil
		}
	}()
	f, err := Parse(raw)
	if err != nil {
		slog.Debug("h2fp: unparsable fingerprint, ignoring", "len", len(raw))
		return nil
	}
	distinct := 0
	if t != nil && ip.IsValid() {
		distinct = t.Observe(ctx, RotationKey(site, ip, f), ua).DistinctUAs
	}
	return Signals(f, ua, distinct)
}

// RotationKey scopes the UA-rotation counter to one fingerprint from one
// source on one site. Per IP, unlike JA4: millions of real Chrome users
// share one h2 fingerprint, so a global per-fingerprint counter would fire
// on every popular browser. The fingerprint is hashed to keep keys short.
func RotationKey(site string, ip netip.Addr, f Fingerprint) string {
	h := fnv.New64a()
	h.Write([]byte(f.String()))
	return fmt.Sprintf("h2:%s:%s:%016x", site, ip, h.Sum64())
}
