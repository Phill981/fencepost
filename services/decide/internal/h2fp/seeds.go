package h2fp

import "slices"

// Kind says what produced a seed fingerprint.
type Kind int

const (
	Browser Kind = iota + 1
	Library
)

// Seed is one known client fingerprint.
type Seed struct {
	Name   string // "chrome", "go-net-http", ...
	Kind   Kind
	Family string // browser family a UA would claim ("chrome", "firefox", "safari"); "" for libraries
	FP     string // Akamai format
	// AnyPriority: the PRIORITY part is not compared (see the Firefox note).
	AnyPriority bool
	// AnyPseudo: the pseudo-header order is not compared (node:http2 sends
	// them in the order the calling code put them in its headers object).
	AnyPseudo bool
	Source    string

	fp Fingerprint
}

// seeds is a deliberately small embedded SEED list, NOT an authoritative
// fingerprint database — the same caveat as the JA4 seed in internal/ja4 and
// the datacenter CIDR seed in internal/score; production replaces/extends it
// via the table publisher. Only values with a source are listed:
//
//   - Browsers: real-browser captures shipped as test signatures by
//     curl-impersonate (github.com/lexiforest/curl-impersonate,
//     tests/signatures/*.yaml).
//   - Libraries: measured on 2026-10-15 against a local h2c capture server
//     (golang.org/x/net/http2 Framer + hpack) with the client versions named;
//     the Go entry also matches net/http's source (internal/http2
//     transport.go: ENABLE_PUSH 0, INITIAL_WINDOW_SIZE 4 MiB, MAX_FRAME_SIZE
//     1 MiB, MAX_HEADER_LIST_SIZE 10 MiB, connection WINDOW_UPDATE 1 GiB;
//     httpcommon writes :authority :method :path :scheme).
//
// Clients that impersonate a browser on the wire (curl-impersonate,
// curl_cffi, tls-client) produce the browser's value by design; they are
// caught, if at all, by the UA-rotation counter and the other layers.
var seeds = []Seed{
	{
		Name: "chrome", Kind: Browser, Family: "chrome",
		FP:     "1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p",
		Source: "curl-impersonate tests/signatures/chrome_150.0.7871.127_macOS.yaml (also Edge/Opera/other Chromium)",
	},
	{
		// Firefox: the signature lists no PRIORITY frames, but its first
		// HEADERS is on stream 15, i.e. streams 3-13 were opened for
		// something the capture does not show (older Firefox sent PRIORITY
		// frames for a 3..13 dependency tree). PRIORITY is not compared.
		Name: "firefox", Kind: Browser, Family: "firefox",
		FP:          "1:65536;2:0;4:131072;5:16384|12517377|0|m,p,a,s",
		AnyPriority: true,
		Source:      "curl-impersonate tests/signatures/firefox_144.0.0_linux.yaml and firefox_133.0.3_linux.yaml",
	},
	{
		Name: "safari-18", Kind: Browser, Family: "safari",
		FP:     "2:0;3:100;4:2097152;8:1;9:1|10420225|0|m,s,a,p",
		Source: "curl-impersonate tests/signatures/safari_18.0_macOS.yaml",
	},
	{
		Name: "safari-26", Kind: Browser, Family: "safari",
		FP:     "2:0;3:100;4:2097152;9:1|10420225|0|m,s,a,p",
		Source: "curl-impersonate tests/signatures/safari_26.0.1_macOS.yaml and safari_26.0_iOS.yaml",
	},
	{
		Name: "go-net-http", Kind: Library,
		FP:     "2:0;4:4194304;5:1048576;6:10485760|1073741824|0|a,m,p,s",
		Source: "measured: Go 1.27.2 net/http client (h2c); matches net/http/internal/http2/transport.go",
	},
	{
		Name: "curl", Kind: Library,
		FP:     "3:100;4:10485760;2:0|1048510465|0|m,s,a,p",
		Source: "measured: curl 8.7.1 / nghttp2 1.62.0 (--http2-prior-knowledge)",
	},
	{
		Name: "python-httpx", Kind: Library,
		FP:     "1:4096;2:0;4:65535;5:16384;3:100;6:65536|16777216|0|m,a,s,p",
		Source: "measured: httpx 0.28.1 + h2 4.x (python-hyper), http2=True",
	},
	{
		// node:http2 (and undici/fetch with allowH2, which uses it) sends an
		// empty SETTINGS frame and no connection WINDOW_UPDATE by default.
		Name: "node-http2", Kind: Library,
		FP:        "|0|0|m,a,s,p",
		AnyPseudo: true,
		Source:    "measured: Node.js 24.3.0 http2.connect() defaults",
	},
}

func init() {
	for i := range seeds {
		f, err := Parse(seeds[i].FP)
		if err != nil {
			panic("h2fp: bad seed " + seeds[i].Name)
		}
		seeds[i].fp = f
	}
}

// Seeds returns a copy of the embedded seed list.
func Seeds() []Seed { return slices.Clone(seeds) }

// Match returns the seed f matches, or nil. A full fingerprint is compared
// part by part (settings in order). A partial one is compared on what a
// partial capture can see: the projected settings and the pseudo-header
// order, plus WINDOW_UPDATE / PRIORITY when those happen to be known. A seed
// whose projection is empty (node-http2) never matches a partial capture:
// "nothing but defaults" is too weak to name a client.
func Match(f Fingerprint) *Seed {
	for i := range seeds {
		s := &seeds[i]
		if matches(f, s) {
			return s
		}
	}
	return nil
}

func matches(f Fingerprint, s *Seed) bool {
	if !s.AnyPseudo && f.Pseudo != s.fp.Pseudo {
		return false
	}
	if f.WUKnown && f.WindowUpdate != s.fp.WindowUpdate {
		return false
	}
	if f.PrioKnown && !s.AnyPriority && !slices.Equal(f.Priorities, s.fp.Priorities) {
		return false
	}
	if !f.Partial() {
		return slices.Equal(f.Settings, s.fp.Settings)
	}
	want := s.fp.Projected()
	return len(want) > 0 && slices.Equal(f.Settings, want)
}
