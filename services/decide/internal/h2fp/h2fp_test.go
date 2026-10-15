package h2fp

import (
	"context"
	"fmt"
	"net/netip"
	"strings"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

const (
	chromeFP = "1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p"
	goFP     = "2:0;4:4194304;5:1048576;6:10485760|1073741824|0|a,m,p,s"
	curlFP   = "3:100;4:10485760;2:0|1048510465|0|m,s,a,p"

	chromeUA  = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
	firefoxUA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:144.0) Gecko/20100101 Firefox/144.0"
	safariUA  = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0.1 Safari/605.1.15"
	iosUA     = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/130.0.0.0 Mobile/15E148 Safari/604.1"
)

func mustParse(t *testing.T, s string) Fingerprint {
	t.Helper()
	f, err := Parse(s)
	if err != nil {
		t.Fatalf("Parse(%q): %v", s, err)
	}
	return f
}

func TestParseValid(t *testing.T) {
	f := mustParse(t, chromeFP)
	if f.Partial() {
		t.Fatal("full fingerprint reported partial")
	}
	want := []Setting{{1, 65536}, {2, 0}, {4, 6291456}, {6, 262144}}
	if fmt.Sprint(f.Settings) != fmt.Sprint(want) {
		t.Errorf("settings = %v, want %v", f.Settings, want)
	}
	if !f.WUKnown || f.WindowUpdate != 15663105 {
		t.Errorf("window update = %d known=%v", f.WindowUpdate, f.WUKnown)
	}
	if !f.PrioKnown || len(f.Priorities) != 0 {
		t.Errorf("priorities = %v known=%v", f.Priorities, f.PrioKnown)
	}
	if f.Pseudo != "masp" {
		t.Errorf("pseudo = %q", f.Pseudo)
	}
	if f.String() != chromeFP {
		t.Errorf("round trip = %q", f.String())
	}

	// Priority tuples (the curl_cffi docs' example) and an empty SETTINGS
	// frame (node:http2's default).
	p := mustParse(t, "1:65536;4:131072;5:16384|12517377|3:0:0:201,5:1:3:1|m,p,a,s")
	if len(p.Priorities) != 2 || p.Priorities[0] != (Priority{3, false, 0, 201}) || p.Priorities[1] != (Priority{5, true, 3, 1}) {
		t.Errorf("priorities = %+v", p.Priorities)
	}
	if got := p.String(); got != "1:65536;4:131072;5:16384|12517377|3:0:0:201,5:1:3:1|m,p,a,s" {
		t.Errorf("round trip = %q", got)
	}
	n := mustParse(t, "|0|0|m,a,s,p")
	if len(n.Settings) != 0 || n.String() != "|0|0|m,a,s,p" {
		t.Errorf("empty settings = %v %q", n.Settings, n.String())
	}
}

func TestParseNormalises(t *testing.T) {
	cases := map[string]string{
		"  1:65536;2:0;4:6291456;6:262144|15663105|0|M,A,S,P \n":    chromeFP, // space + case
		"1:65536,2:0,4:6291456,6:262144|15663105|0|m,a,s,p":         chromeFP, // "," between settings
		"1:65536;2:0;4:6291456;6:262144|15663105||masp":             chromeFP, // empty priority, "masp"
		"1:65536; 2:0 ;4:6291456;6:262144 | 15663105 | 0 | m,a,s,p": chromeFP,
	}
	for in, want := range cases {
		f, err := Parse(in)
		if err != nil {
			t.Errorf("Parse(%q): %v", in, err)
			continue
		}
		if f.String() != want {
			t.Errorf("Parse(%q) = %q, want %q", in, f.String(), want)
		}
	}
}

func TestParsePartial(t *testing.T) {
	// What the Node SDK sends for Chrome: unknown WU/PRIORITY, settings as
	// remoteSettings shows them (defaults included, any order).
	f := mustParse(t, "6:262144;5:16384;4:6291456;3:4294967295;2:0;1:65536;8:0|*|*|m,a,s,p")
	if !f.Partial() || f.WUKnown || f.PrioKnown {
		t.Fatalf("want partial, got %+v", f)
	}
	if got := f.String(); got != "1:65536;2:0;4:6291456;6:262144|*|*|m,a,s,p" {
		t.Errorf("partial canonical = %q", got)
	}
	// Ids a capture cannot see (9 = NO_RFC7540_PRIORITIES) are dropped.
	s := mustParse(t, "2:0;3:100;4:2097152;9:1|*|*|m,s,a,p")
	if got := s.String(); got != "2:0;3:100;4:2097152|*|*|m,s,a,p" {
		t.Errorf("projection = %q", got)
	}
	// Only one part unknown is still partial.
	if !mustParse(t, chromeFP[:strings.LastIndex(chromeFP, "|0|")]+"|*|m,a,s,p").Partial() {
		t.Error("unknown priority alone should be partial")
	}
}

func TestParseMalformed(t *testing.T) {
	bad := []string{
		"",
		"garbage",
		"1:65536|15663105|0",                   // 3 parts
		"1:65536|15663105|0|m,a,s,p|x",         // 5 parts
		"1-65536|15663105|0|m,a,s,p",           // bad pair
		"0:1|0|0|m,a,s,p",                      // id 0
		"70000:1|0|0|m,a,s,p",                  // id > uint16
		"1:99999999999|0|0|m,a,s,p",            // value > uint32
		"1:x|0|0|m,a,s,p",                      // non-numeric
		"1:1|-1|0|m,a,s,p",                     // negative WU
		"1:1|abc|0|m,a,s,p",                    // non-numeric WU
		"1:1|0|3:0:0|m,a,s,p",                  // 3-field priority
		"1:1|0|3:2:0:201|m,a,s,p",              // exclusive not 0/1
		"1:1|0|3:0:0:0|m,a,s,p",                // weight 0
		"1:1|0|3:0:0:257|m,a,s,p",              // weight > 256
		"1:1|0|0:0:0:1|m,a,s,p",                // stream 0
		"1:1|0|0|",                             // no pseudo headers
		"1:1|0|0|m,a,s,x",                      // unknown letter
		"1:1|0|0|m,m,s,p",                      // duplicate
		"1:1|0|0|m,a,s,p,p",                    // too long
		strings.Repeat("1:1;", 300) + "|0|0|m", // over MaxLen
		strings.Repeat("1:1;", 40) + "|0|0|m",  // too many settings
		"1:1|0|" + strings.Repeat("3:0:0:1,", 70) + "3:0:0:1|m", // too many priorities
	}
	for _, s := range bad {
		if f, err := Parse(s); err == nil {
			t.Errorf("Parse(%q) = %v, want error", s, f)
		}
	}
}

func TestSeedsParseAndAreDistinct(t *testing.T) {
	full := map[string]string{}
	part := map[string]string{}
	for _, s := range Seeds() {
		if s.Source == "" {
			t.Errorf("seed %s has no source", s.Name)
		}
		if (s.Kind == Browser) != (s.Family != "") {
			t.Errorf("seed %s: kind/family mismatch", s.Name)
		}
		f := mustParse(t, s.FP)
		if prev, dup := full[f.String()]; dup {
			t.Errorf("seed %s duplicates %s", s.Name, prev)
		}
		full[f.String()] = s.Name
		p := projectedPartial(f)
		if len(f.Projected()) > 0 {
			if prev, dup := part[p]; dup {
				t.Errorf("partial projection of %s collides with %s", s.Name, prev)
			}
			part[p] = s.Name
		}
	}
}

// projectedPartial is what the Node SDK would send for a client with fp f.
func projectedPartial(f Fingerprint) string {
	g := f
	g.Settings, g.WUKnown, g.PrioKnown = f.Projected(), false, false
	return g.String()
}

func TestMatch(t *testing.T) {
	cases := []struct {
		fp, want string
	}{
		{chromeFP, "chrome"},
		{goFP, "go-net-http"},
		{curlFP, "curl"},
		{"1:4096;2:0;4:65535;5:16384;3:100;6:65536|16777216|0|m,a,s,p", "python-httpx"},
		{"2:0;3:100;4:2097152;9:1|10420225|0|m,s,a,p", "safari-26"},
		{"2:0;3:100;4:2097152;8:1;9:1|10420225|0|m,s,a,p", "safari-18"},
		// Firefox: PRIORITY is not compared (see the seed note).
		{"1:65536;2:0;4:131072;5:16384|12517377|0|m,p,a,s", "firefox"},
		{"1:65536;2:0;4:131072;5:16384|12517377|3:0:0:201,5:0:0:101|m,p,a,s", "firefox"},
		// node:http2: any pseudo order.
		{"|0|0|p,m,a,s", "node-http2"},
		// Partial captures.
		{"1:65536;2:0;4:6291456;6:262144|*|*|m,a,s,p", "chrome"},
		{"2:0;4:4194304;5:1048576;6:10485760|*|*|a,m,p,s", "go-net-http"},
		{"2:0;3:100;4:10485760|*|*|m,s,a,p", "curl"},
		{"2:0;3:100;6:65536|*|*|m,a,s,p", "python-httpx"},
		{"2:0;3:100;4:2097152|*|*|m,s,a,p", "safari-26"},
		// Partial with a known part that contradicts the seed: no match.
		{"1:65536;2:0;4:6291456;6:262144|1|*|m,a,s,p", ""},
		// Node's empty projection never matches partially.
		{"|*|*|m,a,s,p", ""},
		// Settings order matters on a full fingerprint.
		{"2:0;1:65536;4:6291456;6:262144|15663105|0|m,a,s,p", ""},
		// Different pseudo order.
		{"1:65536;2:0;4:6291456;6:262144|15663105|0|m,s,a,p", ""},
		// Unknown client.
		{"1:1|1|0|m,a,s,p", ""},
	}
	for _, c := range cases {
		got := ""
		if s := Match(mustParse(t, c.fp)); s != nil {
			got = s.Name
		}
		if got != c.want {
			t.Errorf("Match(%q) = %q, want %q", c.fp, got, c.want)
		}
	}
}

func TestClaimedBrowser(t *testing.T) {
	cases := map[string]string{
		chromeUA:  "chrome",
		firefoxUA: "firefox",
		safariUA:  "safari",
		iosUA:     "safari", // Chrome on iOS uses WebKit's stack
		"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36 Edg/150.0.0.0": "chrome",
		"Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/150.0.0.0 Safari/537.36":                 "chrome",
		"curl/8.7.1":          "",
		"python-httpx/0.28.1": "",
		"Go-http-client/2.0":  "",
		"":                    "",
		"Mozilla/5.0 (compatible; ExampleBot/1.0)": "",
	}
	for ua, want := range cases {
		if got := ClaimedBrowser(ua); got != want {
			t.Errorf("ClaimedBrowser(%q) = %q, want %q", ua, got, want)
		}
	}
}

func sum(sigs []score.Signal) int {
	n := 0
	for _, s := range sigs {
		n += s.Weight
	}
	return n
}

func evidence(sigs []score.Signal) string {
	var ev []string
	for _, s := range sigs {
		ev = append(ev, s.Evidence)
	}
	return strings.Join(ev, ",")
}

func TestSignalWeights(t *testing.T) {
	cases := []struct {
		name, fp, ua string
		distinct     int
		weight       int
		ev           string
	}{
		{"chrome UA on Go fingerprint", goFP, chromeUA, 1, score.WH2LibraryFP, "h2:library_fp:go-net-http"},
		{"safari UA on curl fingerprint", curlFP, safariUA, 1, score.WH2LibraryFP, "h2:library_fp:curl"},
		{"chrome UA on partial Go capture", "2:0;4:4194304;5:1048576;6:10485760|*|*|a,m,p,s", chromeUA, 1,
			score.WH2LibraryFPPartial, "h2:library_fp:go-net-http:partial"},
		{"chrome UA on firefox fingerprint", "1:65536;2:0;4:131072;5:16384|12517377|0|m,p,a,s", chromeUA, 1,
			score.WH2BrowserMismatch, "h2:browser_mismatch:chrome/firefox"},
		{"chrome UA on chrome fingerprint", chromeFP, chromeUA, 1, score.WH2BrowserFP, "h2:browser_fp:chrome"},
		{"iOS Chrome on safari fingerprint", "2:0;3:100;4:2097152;9:1|10420225|0|m,s,a,p", iosUA, 1,
			score.WH2BrowserFP, "h2:browser_fp:safari"},
		{"honest library UA: neutral (layer 2 covers it)", goFP, "Go-http-client/2.0", 1, 0, ""},
		{"unknown fingerprint: neutral", "1:1|1|0|m,a,s,p", chromeUA, 1, 0, ""},
		{"browser fp without browser UA: neutral", chromeFP, "MyApp/1.0", 1, 0, ""},
		{"rotation on a library fp", goFP, chromeUA, RotationThreshold + 1,
			score.WH2Rotation + score.WH2LibraryFP, "h2:ua_rotation,h2:library_fp:go-net-http"},
		{"rotation cancels the browser credit", chromeFP, chromeUA, RotationThreshold + 1,
			score.WH2Rotation, "h2:ua_rotation"},
		{"at the threshold: no rotation", chromeFP, chromeUA, RotationThreshold, score.WH2BrowserFP, "h2:browser_fp:chrome"},
	}
	for _, c := range cases {
		sigs := Signals(mustParse(t, c.fp), c.ua, c.distinct)
		if got := sum(sigs); got != c.weight {
			t.Errorf("%s: weight %d, want %d (%v)", c.name, got, c.weight, sigs)
		}
		if got := evidence(sigs); got != c.ev {
			t.Errorf("%s: evidence %q, want %q", c.name, got, c.ev)
		}
	}
}

// h2 is evidence, never a verdict: the worst case from this layer alone must
// stay below the likely_automation edge (60), and the browser credit is small.
func TestWeightsNeverBlockAlone(t *testing.T) {
	worst := score.WH2Rotation + max(score.WH2LibraryFP, score.WH2LibraryFPPartial, score.WH2BrowserMismatch)
	if worst >= 60 {
		t.Fatalf("h2 alone can reach %d (>= 60)", worst)
	}
	if score.WH2BrowserFP >= 0 || score.WH2BrowserFP < -10 {
		t.Fatalf("browser credit %d should be a small negative", score.WH2BrowserFP)
	}
	// Fold the worst case into an otherwise clean, inconclusive result.
	r := score.Apply(score.Result{Family: "unknown", Group: "unknown", Band: "human"},
		Signals(mustParse(t, goFP), chromeUA, RotationThreshold+1))
	if r.Score >= 60 || r.Group != "unknown" {
		t.Errorf("h2 alone produced score %d group %s", r.Score, r.Group)
	}
}

func TestEvaluateFailsOpenAndCountsRotation(t *testing.T) {
	ctx := context.Background()
	ip := netip.MustParseAddr("84.112.33.10")
	tr := ja4.NewMemory()

	for _, raw := range []string{"", "garbage", "1:1|0|0|zz", strings.Repeat("x", 5000)} {
		if sigs := Evaluate(ctx, tr, "site", ip, raw, chromeUA); sigs != nil {
			t.Errorf("Evaluate(%q) = %v, want nil", raw, sigs)
		}
	}

	// Rotation: > threshold distinct UAs on one fp from one IP.
	var sigs []score.Signal
	for i := range RotationThreshold + 1 {
		sigs = Evaluate(ctx, tr, "site", ip, chromeFP, fmt.Sprintf("Mozilla/5.0 Chrome/%d.0 Safari/537.36", 120+i))
	}
	if evidence(sigs) != "h2:ua_rotation" {
		t.Errorf("after rotation: %v", sigs)
	}
	// Scoped per IP: another source with the same fingerprint is clean.
	other := Evaluate(ctx, tr, "site", netip.MustParseAddr("84.112.33.11"), chromeFP, chromeUA)
	if evidence(other) != "h2:browser_fp:chrome" {
		t.Errorf("other IP: %v", other)
	}
	// ...and per site.
	if ev := evidence(Evaluate(ctx, tr, "site2", ip, chromeFP, chromeUA)); ev != "h2:browser_fp:chrome" {
		t.Errorf("other site: %v", ev)
	}
	// Equivalent spellings of one fingerprint share a counter.
	a := RotationKey("s", ip, mustParse(t, chromeFP))
	b := RotationKey("s", ip, mustParse(t, "1:65536,2:0,4:6291456,6:262144|15663105||masp"))
	if a != b {
		t.Errorf("rotation keys differ: %s vs %s", a, b)
	}

	// No tracker or no IP: seed signals still work, rotation never fires.
	if ev := evidence(Evaluate(ctx, nil, "site", ip, goFP, chromeUA)); ev != "h2:library_fp:go-net-http" {
		t.Errorf("nil tracker: %v", ev)
	}
	if ev := evidence(Evaluate(ctx, tr, "site", netip.Addr{}, goFP, chromeUA)); ev != "h2:library_fp:go-net-http" {
		t.Errorf("invalid IP: %v", ev)
	}
}

type panicTracker struct{}

func (panicTracker) Observe(context.Context, string, string) ja4.Stats { panic("boom") }

func TestEvaluateRecoversFromPanic(t *testing.T) {
	sigs := Evaluate(context.Background(), panicTracker{}, "s", netip.MustParseAddr("1.2.3.4"), chromeFP, chromeUA)
	if sigs != nil {
		t.Errorf("want nil after panic, got %v", sigs)
	}
}
