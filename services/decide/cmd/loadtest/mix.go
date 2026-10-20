package main

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"math/rand/v2"
	"net/netip"
	"os"
	"strconv"
	"strings"
	"time"
)

// Request classes of the mix. The SDKs answer confident bots from their
// local fast path, so the traffic decide sees is mostly what the SDK could not
// settle: browsers, unverifiable or spoofed bot claims, raw tools and signed
// agents. Verified bots are still part of the mix (cache misses, SDKs without
// tables yet).
const (
	classHuman   = "human"
	classBot     = "bot"
	classUnknown = "unknown"
	classSigned  = "signed"
)

var classes = []string{classHuman, classBot, classUnknown, classSigned}

// parseMix reads "human=60,bot=20,unknown=15,signed=5" into cumulative weights.
func parseMix(s string) ([]float64, error) {
	w := map[string]float64{}
	for _, part := range strings.Split(s, ",") {
		k, v, ok := strings.Cut(strings.TrimSpace(part), "=")
		if !ok {
			return nil, fmt.Errorf("mix: %q is not class=weight", part)
		}
		f, err := strconv.ParseFloat(v, 64)
		if err != nil || f < 0 {
			return nil, fmt.Errorf("mix: bad weight %q", v)
		}
		w[k] = f
	}
	var total float64
	for k := range w {
		known := false
		for _, c := range classes {
			known = known || c == k
		}
		if !known {
			return nil, fmt.Errorf("mix: unknown class %q (want %v)", k, classes)
		}
		total += w[k]
	}
	if total == 0 {
		return nil, fmt.Errorf("mix: all weights are zero")
	}
	cum := make([]float64, len(classes))
	var acc float64
	for i, c := range classes {
		acc += w[c] / total
		cum[i] = acc
	}
	return cum, nil
}

var browserUAs = []string{
	"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
	"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36 Edg/149.0.0.0",
	"Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:142.0) Gecko/20100101 Firefox/142.0",
	"Mozilla/5.0 (Macintosh; Intel Mac OS X 15_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Safari/605.1.15",
	"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
}

var browserJA4 = []string{
	"t13d1516h2_8daaf6152771_02713d6af862",
	"t13d1715h2_5b57614c22b0_3d5424432f57",
	"t13d1517h2_8daaf6152771_b0da82dd1658",
}

const chromeH2 = "1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p"

var paths = []string{"/", "/blog/post-1", "/blog/post-2", "/blog/2026/10/fencepost", "/docs/install", "/pricing",
	"/static/app.js", "/static/site.css", "/api/search?q=x", "/blog/feed.xml"}

// botClaim is a declared bot UA plus where its real traffic comes from
// (empty = the family publishes no ranges, so any IP is "unverified").
type botClaim struct {
	ua     string
	ranges []netip.Prefix
}

var rawTools = []string{
	"curl/8.9.1", "python-requests/2.32.3", "Go-http-client/1.1", "Scrapy/2.11.2 (+https://scrapy.org)",
	"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) HeadlessChrome/150.0.0.0 Safari/537.36",
	"", "axios/1.7.7", "Wget/1.24.5",
}

// datacenterPrefixes are cloud ranges raw tools come from (Hetzner, AWS, OVH,
// DigitalOcean examples).
var datacenterPrefixes = []netip.Prefix{
	netip.MustParsePrefix("95.216.0.0/16"), netip.MustParsePrefix("3.80.0.0/12"),
	netip.MustParsePrefix("51.68.0.0/16"), netip.MustParsePrefix("159.89.0.0/16"),
}

// Mix builds request bodies. One Mix per dispatcher goroutine (not shared).
type Mix struct {
	cum      []float64
	rng      *rand.Rand
	visitors int
	bots     []botClaim
	signer   *signer
	site     string
}

func newMix(cum []float64, seed uint64, visitors int, bots []botClaim, sg *signer, site string) *Mix {
	return &Mix{cum: cum, rng: rand.New(rand.NewPCG(seed, seed^0x9e3779b97f4a7c15)), visitors: visitors,
		bots: bots, signer: sg, site: site}
}

type decideBody struct {
	Site      string      `json:"site"`
	RID       string      `json:"rid"`
	IP        string      `json:"ip"`
	Method    string      `json:"method"`
	Path      string      `json:"path"`
	UA        string      `json:"ua"`
	Authority string      `json:"authority,omitempty"`
	Hdr       [][2]string `json:"hdr"`
	JA4       *string     `json:"ja4"`
	Tok       *string     `json:"tok"`
	H2        string      `json:"h2,omitempty"`
}

// Next returns the class and the JSON body of one request.
func (m *Mix) Next(n uint64) (string, []byte) {
	r := m.rng.Float64()
	class := classes[len(classes)-1]
	for i, c := range m.cum {
		if r < c {
			class = classes[i]
			break
		}
	}
	b := decideBody{Site: m.site, RID: "lt" + strconv.FormatUint(n, 36), Method: "GET",
		Path: paths[m.rng.IntN(len(paths))], Authority: "shop.example"}
	switch class {
	case classHuman:
		// A visitor pool: the same visitor comes back, so rate counters and
		// behaviour keys see repeat traffic, as on a real site.
		v := m.rng.IntN(m.visitors)
		b.IP = visitorIP(v)
		b.UA = browserUAs[v%len(browserUAs)]
		ja4 := browserJA4[v%len(browserJA4)]
		b.JA4 = &ja4
		if v%2 == 0 {
			b.H2 = chromeH2
		}
		b.Hdr = [][2]string{{"accept", "text/html,application/xhtml+xml"}, {"accept-language", "de-AT,de;q=0.9,en;q=0.8"},
			{"accept-encoding", "gzip, deflate, br, zstd"}, {"sec-fetch-mode", "navigate"}, {"sec-fetch-site", "none"},
			{"sec-ch-ua-platform", `"macOS"`}, {"upgrade-insecure-requests", "1"}}
	case classBot:
		c := m.bots[m.rng.IntN(len(m.bots))]
		b.UA = "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; " + c.ua + "; +https://example.com/bot)"
		// Two in three from the operator's own ranges, the rest spoofed.
		if len(c.ranges) > 0 && m.rng.IntN(3) != 0 {
			b.IP = randomIn(m.rng, c.ranges[m.rng.IntN(len(c.ranges))])
		} else {
			b.IP = randomIn(m.rng, datacenterPrefixes[m.rng.IntN(len(datacenterPrefixes))])
		}
		b.Hdr = [][2]string{{"accept", "*/*"}, {"accept-encoding", "gzip"}}
	case classUnknown:
		b.UA = rawTools[m.rng.IntN(len(rawTools))]
		b.IP = randomIn(m.rng, datacenterPrefixes[m.rng.IntN(len(datacenterPrefixes))])
		b.Hdr = [][2]string{{"accept", "*/*"}}
		if m.rng.IntN(10) == 0 {
			b.Path = "/wp-login.php" // honeypot hit
		}
	case classSigned:
		b.UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36 ChatGPT-User/1.0"
		b.IP = randomIn(m.rng, datacenterPrefixes[0])
		b.Path = "/blog/post-1"
		b.Hdr = m.signer.headers(b.Authority, b.Method, b.Path)
	}
	out, _ := json.Marshal(&b)
	return class, out
}

func visitorIP(v int) string {
	if v%4 == 0 { // a quarter of visitors on IPv6
		return fmt.Sprintf("2a02:8388:%x:%x::%x", (v>>16)&0xffff, v&0xffff, v%251+1)
	}
	return fmt.Sprintf("84.%d.%d.%d", 112+(v>>16)%64, (v>>8)&0xff, v&0xff)
}

func randomIn(rng *rand.Rand, p netip.Prefix) string {
	a := p.Masked().Addr()
	if !a.Is4() {
		return a.String()
	}
	host := 32 - p.Bits()
	b := a.As4()
	base := uint32(b[0])<<24 | uint32(b[1])<<16 | uint32(b[2])<<8 | uint32(b[3])
	if host > 0 {
		base += uint32(rng.Uint64() & (1<<host - 1))
	}
	return netip.AddrFrom4([4]byte{byte(base >> 24), byte(base >> 16), byte(base >> 8), byte(base)}).String()
}

// botClaims reads the declared bot UAs (and their ranges) from a bots.json.
func botClaims(path string) ([]botClaim, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var doc struct {
		Families []struct {
			UATokens []string `json:"ua_tokens"`
			IPRanges []string `json:"ip_ranges"`
		} `json:"families"`
		SearchEngines []struct {
			UATokens []string `json:"ua_tokens"`
			IPRanges []string `json:"ip_ranges"`
		} `json:"search_engines"`
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		return nil, err
	}
	var out []botClaim
	add := func(tokens, ranges []string) {
		if len(tokens) == 0 {
			return
		}
		c := botClaim{ua: tokens[0] + "/1.0"}
		for _, r := range ranges {
			if p, err := netip.ParsePrefix(r); err == nil && p.Addr().Is4() {
				c.ranges = append(c.ranges, p)
			}
		}
		out = append(out, c)
	}
	for _, f := range doc.Families {
		add(f.UATokens, f.IPRanges)
	}
	for _, e := range doc.SearchEngines {
		add(e.UATokens, e.IPRanges)
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("%s: no bot families", path)
	}
	return out, nil
}

// signer produces Web Bot Auth (RFC 9421) headers for the signed-crawler
// class, the same shape as ChatGPT agent sends.
type signer struct {
	priv   ed25519.PrivateKey
	keyid  string
	origin string
}

func (s *signer) headers(authority, method, path string) [][2]string {
	now := time.Now().Unix()
	params := fmt.Sprintf(`("@authority" "@method" "@path" "signature-agent");created=%d;expires=%d;keyid="%s";alg="ed25519";tag="web-bot-auth"`,
		now, now+300, s.keyid)
	base := "\"@authority\": " + authority + "\n\"@method\": " + method + "\n\"@path\": " + path + "\n" +
		"\"signature-agent\": \"" + s.origin + "\"\n\"@signature-params\": " + params
	sig := ed25519.Sign(s.priv, []byte(base))
	return [][2]string{
		{"accept", "*/*"},
		{"signature-agent", `"` + s.origin + `"`},
		{"signature-input", "sig1=" + params},
		{"signature", "sig1=:" + base64.StdEncoding.EncodeToString(sig) + ":"},
	}
}
