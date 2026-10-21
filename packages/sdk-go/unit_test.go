package fencepost

import (
	"net/http/httptest"
	"regexp"
	"strings"
	"testing"
	"time"
)

func TestCIDRv4(t *testing.T) {
	cases := []struct {
		cidr, ip string
		want     bool
	}{
		{"20.171.206.0/24", "20.171.206.9", true},
		{"20.171.206.0/24", "20.171.207.9", false},
		{"20.15.240.0/20", "20.15.255.255", true},
		{"20.15.240.0/20", "20.16.0.0", false},
		{"0.0.0.0/0", "8.8.8.8", true},
		{"10.0.0.5/8", "10.200.1.1", true}, // host bits ignored
		{"192.0.2.1", "192.0.2.1", true},   // bare IP
		{"192.0.2.1", "192.0.2.2", false},
		{"192.0.2.1/32", "192.0.2.1", true},
	}
	for _, c := range cases {
		if got := cidrContains(c.cidr, c.ip); got != c.want {
			t.Errorf("cidrContains(%q, %q) = %v, want %v", c.cidr, c.ip, got, c.want)
		}
	}
}

func TestCIDRv6(t *testing.T) {
	cases := []struct {
		cidr, ip string
		want     bool
	}{
		{"2a01:4f8::/32", "2a01:4f8:c17:1::1", true},
		{"2a01:4f8::/32", "2a01:4f9::1", false},
		{"2001:4860:4801:10::/64", "2001:4860:4801:10:abcd::1", true},
		{"2001:4860:4801:10::/64", "2001:4860:4801:11::1", false},
		{"::/0", "::1", true},
		{"fe80::/10", "fe80::1%eth0", true}, // zone stripped
		{"2a01:4f8::/32", "20.171.206.9", false},
	}
	for _, c := range cases {
		if got := cidrContains(c.cidr, c.ip); got != c.want {
			t.Errorf("cidrContains(%q, %q) = %v, want %v", c.cidr, c.ip, got, c.want)
		}
	}
}

func TestCIDRMappedAndInvalid(t *testing.T) {
	if !cidrContains("192.0.2.0/24", "::ffff:192.0.2.1") {
		t.Error("IPv4-mapped IPv6 should match its IPv4 range")
	}
	for _, c := range [][2]string{
		{"not-a-cidr", "1.2.3.4"}, {"1.2.3.0/33", "1.2.3.4"}, {"1.2.3.0/24", "1.2.3"},
		{"1.2.3.0/24", ""}, {"", "1.2.3.4"}, {"1.2.3.0/x", "1.2.3.4"}, {"::1/129", "::1"},
	} {
		if cidrContains(c[0], c[1]) {
			t.Errorf("cidrContains(%q, %q) should be false", c[0], c[1])
		}
	}
	if got := len(compilePrefixes([]string{"1.2.3.0/24", "garbage", "::/0"})); got != 2 {
		t.Errorf("compilePrefixes kept %d, want 2", got)
	}
}

func TestRouteMatching(t *testing.T) {
	cases := []struct {
		pattern, path string
		want          bool
	}{
		{"/blog", "/blog", true},
		{"/blog", "/blog/x", false},
		{"/blog/:slug", "/blog/hello", true},
		{"/blog/:slug", "/blog", false},
		{"/blog/:slug", "/blog/a/b", false},
		{"/blog/:path*", "/blog", true},
		{"/blog/:path*", "/blog/a/b/c", true},
		{"/blog/:path*", "/blogs", false},
		{"/docs/:rest+", "/docs", false},
		{"/docs/:rest+", "/docs/a/b", true},
		{"/docs/*", "/docs", false},
		{"/docs/*", "/docs/a/b", true},
		{"/api/*/items", "/api/v1/items", true},
		{"/api/*/items", "/api/v1/v2/items", false},
		{"/api/*/items", "/api/items", false},
	}
	for _, c := range cases {
		if got := matchesRoute(c.path, []string{c.pattern}); got != c.want {
			t.Errorf("matchesRoute(%q, %q) = %v, want %v", c.path, c.pattern, got, c.want)
		}
	}
	if !matchesRoute("/anything", nil) {
		t.Error("no routes should match everything")
	}
	if !matchesRoute("/docs/x", []string{"/blog/:p*", "/docs/*"}) {
		t.Error("any of several patterns should match")
	}
}

func TestExtractBasics(t *testing.T) {
	r := newReq("get", "/blog/x?utm=1", "Mozilla/5.0",
		"Referer", "https://ex.com/", "Accept", "text/html", "Sec-Fetch-Mode", "navigate",
		"Accept-Language", "en", "X-Other", "dropped", "X-Forwarded-For", "1.1.1.1")
	f := extract(r, ipPolicy{})
	if f.IP != "203.0.113.7" {
		t.Errorf("ip = %q, want RemoteAddr host", f.IP)
	}
	if f.Method != "GET" || f.Path != "/blog/x" || f.UA != "Mozilla/5.0" {
		t.Errorf("unexpected features %+v", f)
	}
	var names []string
	for _, h := range f.Hdr {
		names = append(names, h[0])
	}
	if got := strings.Join(names, ","); got != "accept,accept-language,referer,sec-fetch-mode" {
		t.Errorf("header order = %s", got)
	}
	if f.Authority != "" || f.Query != "" {
		t.Errorf("unsigned request must not carry authority/query: %+v", f)
	}
}

func TestExtractTrustProxy(t *testing.T) {
	r := newReq("GET", "/", "ua", "X-Forwarded-For", "192.0.2.66, 198.51.100.4 , 10.0.0.1")
	if ip := extract(r, ipPolicy{}).IP; ip != "203.0.113.7" {
		t.Errorf("default: ip = %q, want the socket peer", ip)
	}
	// TrustProxy is now loopback + private, walked from the right: a spoofed
	// leftmost entry never wins, and an untrusted peer is the client.
	legacy := New(Config{TrustProxy: true})
	defer legacy.Close()
	if ip := extract(r, legacy.ipPolicy).IP; ip != "203.0.113.7" {
		t.Errorf("TrustProxy, public peer: ip = %q, want the peer", ip)
	}
	r.RemoteAddr = "10.0.0.2:1234"
	if ip := extract(r, legacy.ipPolicy).IP; ip != "198.51.100.4" {
		t.Errorf("TrustProxy, private peer: ip = %q, want the first untrusted hop", ip)
	}
	r3 := newReq("GET", "/", "ua")
	r3.RemoteAddr = "[2001:db8::1]:443"
	if ip := extract(r3, ipPolicy{}).IP; ip != "2001:db8::1" {
		t.Errorf("v6 RemoteAddr: ip = %q", ip)
	}
}

func TestExtractWebBotAuthSigned(t *testing.T) {
	r := newReq("GET", "https://shop.example/products?id=7&x=y", "Mozilla/5.0 ChatGPT-User",
		"Signature-Input", `sig1=("@authority" "signature-agent");created=1;keyid="k";tag="web-bot-auth"`,
		"Signature", "sig1=:AAAA:",
		"Signature-Agent", `"https://chatgpt.com"`)
	f := extract(r, ipPolicy{})
	want := map[string]bool{"signature": false, "signature-input": false, "signature-agent": false}
	for _, h := range f.Hdr {
		if _, ok := want[h[0]]; ok {
			want[h[0]] = true
		}
	}
	for k, seen := range want {
		if !seen {
			t.Errorf("%s not forwarded in hdr", k)
		}
	}
	if f.Authority != "shop.example" {
		t.Errorf("authority = %q, want Host", f.Authority)
	}
	if f.Query != "id=7&x=y" {
		t.Errorf("query = %q", f.Query)
	}
	// Repeated signature lines are joined, every occurrence kept.
	r.Header.Add("Signature", "sig2=:BBBB:")
	if v := headerValue(extract(r, ipPolicy{}).Hdr, "signature"); v != "sig1=:AAAA:, sig2=:BBBB:" {
		t.Errorf("repeated signature = %q", v)
	}
}

func TestExtractToken(t *testing.T) {
	r := newReq("GET", "/", "ua", "Cookie", "a=1; _fencepost=tok.abc%2Edef.42; b=2")
	if tok := extract(r, ipPolicy{}).Tok; tok != "tok.abc.def.42" {
		t.Errorf("cookie tok = %q", tok)
	}
	r.Header.Set("X-Fencepost-Token", "from-header")
	if tok := extract(r, ipPolicy{}).Tok; tok != "from-header" {
		t.Errorf("header should win, tok = %q", tok)
	}
	if tok := extract(newReq("GET", "/", "ua"), ipPolicy{}).Tok; tok != "" {
		t.Errorf("no token expected, got %q", tok)
	}
}

func fp(ua, ip string) Features { return Features{UA: ua, IP: ip, Path: "/", Method: "GET"} }

func TestFastPathVerifiedFamily(t *testing.T) {
	tables := compileTables(testTables())
	pol := &Policy{Purposes: map[string]Verdict{"training": VerdictBlock}}
	info, ok := fastPath(fp("Mozilla/5.0; GPTBot/1.1", "20.171.206.9"), tables, pol)
	if !ok || info.Verdict != VerdictBlock || info.Family != "openai:gptbot" || !info.Verified {
		t.Fatalf("verified family: got %+v ok=%v", info, ok)
	}
	if _, ok := fastPath(fp("GPTBot/1.1", "2a01:4f8:1::5"), tables, pol); !ok {
		t.Error("IPv6 range should verify too")
	}
	pol2 := &Policy{Families: map[string]Verdict{"openai:gptbot": VerdictAllow}, Purposes: map[string]Verdict{"training": VerdictBlock}}
	if info, _ := fastPath(fp("GPTBot/1.1", "20.171.206.9"), tables, pol2); info.Verdict != VerdictAllow {
		t.Errorf("family entry should beat purpose, got %s", info.Verdict)
	}
}

func TestFastPathImpersonatorFallsThrough(t *testing.T) {
	tables := compileTables(testTables())
	pol := &Policy{DefaultFamily: VerdictBlock}
	if _, ok := fastPath(fp("GPTBot/1.1", "198.51.100.1"), tables, pol); ok {
		t.Error("GPTBot UA from outside its ranges must defer to the API")
	}
	if _, ok := fastPath(fp("GPTBot/1.1", "20.171.206.9"), tables, nil); ok {
		t.Error("no policy entry must defer to the API")
	}
	if _, ok := fastPath(fp("Mozilla/5.0", "20.171.206.9"), tables, pol); ok {
		t.Error("browser UA must defer")
	}
}

func TestFastPathSearchEngineTieDefers(t *testing.T) {
	tables := compileTables(testTables())
	pol := &Policy{DefaultFamily: VerdictLimit, Purposes: map[string]Verdict{"search": VerdictLimit}}
	// Verified IP and a family token — but the UA names a search engine, so
	// the API (which resolves the tie for the search engine) must decide.
	ua := "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm)"
	if info, ok := fastPath(fp(ua, "157.55.39.10"), tables, pol); ok {
		t.Fatalf("search engine UA decided locally: %+v", info)
	}
}

func TestFastPathRawTool(t *testing.T) {
	tables := compileTables(testTables())
	if _, ok := fastPath(fp("curl/8.4.0", "1.2.3.4"), tables, nil); ok {
		t.Error("raw tool without policy must defer")
	}
	info, ok := fastPath(fp("Go-http-client/1.1", "1.2.3.4"), tables, &Policy{RawTools: VerdictLimit})
	if !ok || info.Verdict != VerdictLimit || info.Family != "raw-tool" {
		t.Errorf("raw tool: %+v ok=%v", info, ok)
	}
	// Events carry Verified; true here would file the tool as a verified crawler.
	if info.Verified {
		t.Error("a raw tool must never be reported as verified")
	}
	if _, ok := fastPath(fp("curling-fan/1.0", "1.2.3.4"), tables, &Policy{RawTools: VerdictLimit}); ok {
		t.Error("word boundary: curling-fan is not curl")
	}
}

func TestVerdictCacheLRUAndTTL(t *testing.T) {
	clk := &fakeClock{t: time.Unix(1_700_000_000, 0)}
	c := newVerdictCache(2, clk.now)
	c.set("a", verdictInfo{Verdict: VerdictBlock}, 10)
	c.set("b", verdictInfo{Verdict: VerdictLimit}, 10)
	c.get("a") // a is now most recent
	c.set("c", verdictInfo{Verdict: VerdictAllow}, 10)
	if _, ok := c.get("b"); ok {
		t.Error("b should have been evicted (LRU)")
	}
	if _, ok := c.get("a"); !ok {
		t.Error("a should survive")
	}
	if c.len() != 2 {
		t.Errorf("len = %d", c.len())
	}
	clk.advance(10 * time.Second)
	if _, ok := c.get("a"); ok {
		t.Error("a should have expired")
	}
	c.set("z", verdictInfo{}, 0)
	if _, ok := c.get("z"); ok {
		t.Error("ttl 0 must not be cached")
	}
}

func TestChallengeGuards(t *testing.T) {
	html := "text/html,application/xhtml+xml"
	if !canChallenge("/blog/post", "", html) {
		t.Error("HTML navigation should be challengeable")
	}
	if canChallenge("/api/items", "", "application/json") {
		t.Error("API call must not be challenged")
	}
	if canChallenge("/static/app.js", "", html) || canChallenge("/logo.PNG", "", html) {
		t.Error("assets must not be challenged")
	}
	if canChallenge("/blog/post", "a=1&__fp_c=1", html) {
		t.Error("marker in query must stop a second challenge")
	}
	page, err := challengePage("tok</script>", 18, "/x?<b>")
	if err != nil || strings.Contains(page, "tok</script>") || strings.Contains(page, "<b>") {
		t.Error("challenge config must be script-safe")
	}
	if !strings.Contains(page, `"marker":"__fp_c"`) || !strings.Contains(page, `"cookie":"_fencepost"`) {
		t.Error("page must carry the marker and cookie name")
	}
}

func TestRequestIDFormat(t *testing.T) {
	re := regexp.MustCompile(`^[0-9A-HJKMNP-TV-Z]{26}$`)
	a, b := newRequestID(time.Now()), newRequestID(time.Now())
	if !re.MatchString(a) || a == b {
		t.Errorf("bad request ids %q %q", a, b)
	}
	if exp, ok := decodeJWTExpiry(fakeJWT(time.Unix(2_000_000_000, 0))); !ok || exp.Unix() != 2_000_000_000 {
		t.Errorf("jwt exp decode = %v %v", exp, ok)
	}
	if _, ok := decodeJWTExpiry("garbage"); ok {
		t.Error("garbage jwt has no exp")
	}
}

func TestNilAndNoKeyClient(t *testing.T) {
	var nilClient *Client
	if d := nilClient.Decide(httptest.NewRequest("GET", "/", nil)); d.Verdict != VerdictAllow {
		t.Error("nil client must allow")
	}
	nilClient.Close()

	logs := &logSink{}
	c := New(Config{Logf: logs.logf, Mode: "enforce"})
	defer c.Close()
	for range 3 {
		rec, reached := serve(c, newReq("GET", "/", "curl/8"))
		if !reached || rec.Code != 200 {
			t.Fatal("no-key client must pass through")
		}
	}
	if n := logs.count("no key configured"); n != 1 {
		t.Errorf("no-key warning logged %d times, want 1", n)
	}
}
