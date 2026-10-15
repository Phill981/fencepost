package api

import (
	"bytes"
	"compress/gzip"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/behaviour"
	"github.com/fencepost-dev/fencepost/services/decide/internal/challenge"
	"github.com/fencepost-dev/fencepost/services/decide/internal/events"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ja4"
	"github.com/fencepost-dev/fencepost/services/decide/internal/license"
	"github.com/fencepost-dev/fencepost/services/decide/internal/policy"
	"github.com/fencepost-dev/fencepost/services/decide/internal/ratelimit"
	"github.com/fencepost-dev/fencepost/services/decide/internal/reputation"
	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

func testServer(t *testing.T) (*httptest.Server, *Server) {
	t.Helper()
	store, err := tables.Load("", "")
	if err != nil {
		t.Fatal(err)
	}
	sink := events.NewSink("")
	t.Cleanup(sink.Close)
	s := &Server{
		JWTSecret: []byte("test-secret"),
		Tables:    store,
		Policies:  policy.NewProvider("", ""),
		Keys:      license.NewKeyValidator("", ""),
		Limiter:   ratelimit.NewMemory(),
		Sink:      sink,
		Meter:     events.NewMeter(nil),
	}
	ts := httptest.NewServer(s.Router())
	t.Cleanup(ts.Close)
	return ts, s
}

func getLicense(t *testing.T, ts *httptest.Server, key string) (string, int) {
	t.Helper()
	req, _ := http.NewRequest(http.MethodGet, ts.URL+"/v1/license", nil)
	req.Header.Set("Authorization", "Bearer "+key)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return "", resp.StatusCode
	}
	var out struct {
		JWT    string `json:"jwt"`
		Tables string `json:"tables"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		t.Fatal(err)
	}
	if out.Tables == "" {
		t.Error("license response missing tables version")
	}
	return out.JWT, resp.StatusCode
}

func postDecide(t *testing.T, ts *httptest.Server, jwt string, body map[string]any) (DecideResponse, int) {
	t.Helper()
	b, _ := json.Marshal(body)
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/v1/decide", bytes.NewReader(b))
	req.Header.Set("Authorization", "Bearer "+jwt)
	req.Header.Set("Content-Type", "application/json")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var out DecideResponse
	if resp.StatusCode == http.StatusOK {
		if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
			t.Fatal(err)
		}
	}
	return out, resp.StatusCode
}

func TestHealthz(t *testing.T) {
	ts, _ := testServer(t)
	resp, err := http.Get(ts.URL + "/healthz")
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Errorf("healthz status = %d", resp.StatusCode)
	}
}

func TestLicenseDevKeysAndRejects(t *testing.T) {
	ts, _ := testServer(t)
	jwt, code := getLicense(t, ts, "fp_test_dev")
	if code != http.StatusOK || jwt == "" {
		t.Fatalf("dev key: code=%d jwt empty=%v", code, jwt == "")
	}
	if _, code := getLicense(t, ts, "fp_live_nope"); code != http.StatusUnauthorized {
		t.Errorf("bad key code = %d, want 401", code)
	}
	if _, code := getLicense(t, ts, ""); code != http.StatusUnauthorized {
		t.Errorf("no key code = %d, want 401", code)
	}
}

func TestDecideRequiresLicenseJWT(t *testing.T) {
	ts, _ := testServer(t)
	_, code := postDecide(t, ts, "garbage", map[string]any{"path": "/"})
	if code != http.StatusUnauthorized {
		t.Errorf("code = %d, want 401", code)
	}
}

func TestDecideGPTBotOnBlogIsEnforcedBlock(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	out, code := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "rid": "01JTEST", "ip": "20.171.206.9",
		"method": "GET", "path": "/blog/x",
		"ua":  "Mozilla/5.0 (compatible; GPTBot/1.1; +https://openai.com/gptbot)",
		"hdr": [][]string{{"accept", "*/*"}},
	})
	if code != http.StatusOK {
		t.Fatalf("http code = %d", code)
	}
	if out.Verdict != "block" || out.Status != 403 || out.Mode != "enforce" {
		t.Errorf("got %+v, want block/403/enforce", out)
	}
	if out.Family != "openai:gptbot" || !out.Verified {
		t.Errorf("family/verified = %q/%v", out.Family, out.Verified)
	}
	if out.Score < 85 {
		t.Errorf("score = %d, want >= 85", out.Score)
	}
	if out.TTL != 60 {
		t.Errorf("ttl = %d, want 60", out.TTL)
	}
}

func TestDecideGPTBotOffBlogIsMonitorMode(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	out, _ := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "20.171.206.9", "method": "GET", "path": "/pricing",
		"ua": "GPTBot/1.1",
	})
	if out.Verdict != "block" || out.Mode != "monitor" || out.Status != 200 {
		t.Errorf("got %+v, want block verdict in monitor mode with status 200", out)
	}
}

func TestDecideImpersonatorAndSearchEngine(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	out, _ := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "95.216.10.10", "method": "GET", "path": "/blog/x",
		"ua": "Mozilla/5.0 (compatible; GPTBot/1.1)",
	})
	if out.Family != "spoofed:openai:gptbot" || out.Score < 95 || out.Verified {
		t.Errorf("impersonator: got %+v", out)
	}

	out, _ = postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "66.249.66.1", "method": "GET", "path": "/blog/x",
		"ua": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
	})
	if out.Verdict != "allow" || !out.Verified || out.Family != "google:googlebot" {
		t.Errorf("verified googlebot: got %+v, want allow/verified", out)
	}
}

func TestDecideHumanBrowserAllowed(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	out, _ := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "84.112.33.7", "method": "GET", "path": "/blog/x",
		"ua": "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		"hdr": [][]string{
			{"accept", "text/html"}, {"accept-language", "de-AT,de;q=0.9"}, {"referer", "https://x.dev/"},
		},
	})
	if out.Verdict != "allow" || out.Score >= 20 || out.Family != "unknown" {
		t.Errorf("human: got %+v, want allow/low score/unknown", out)
	}
}

func TestDecideFailOpenOnBadIP(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	out, code := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "not-an-ip", "method": "GET", "path": "/x", "ua": "",
	})
	if code != http.StatusOK {
		t.Fatalf("code = %d, want 200 (fail open)", code)
	}
	if out.Verdict == "" {
		t.Error("empty verdict")
	}
}

func TestTablesEndpointGzip(t *testing.T) {
	ts, s := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	version := s.Tables.Current().Version
	req, _ := http.NewRequest(http.MethodGet, ts.URL+"/v1/tables/"+version, nil)
	req.Header.Set("Authorization", "Bearer "+jwt)
	// Setting Accept-Encoding ourselves disables the transport's transparent
	// decompression, so we can assert the payload really is gzip.
	req.Header.Set("Accept-Encoding", "gzip")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		t.Fatalf("code = %d", resp.StatusCode)
	}
	if resp.Header.Get("Content-Encoding") != "gzip" {
		t.Errorf("Content-Encoding = %q, want gzip", resp.Header.Get("Content-Encoding"))
	}
	gz, err := gzip.NewReader(resp.Body)
	if err != nil {
		t.Fatalf("not gzip: %v", err)
	}
	data, err := io.ReadAll(gz)
	if err != nil {
		t.Fatal(err)
	}
	var tb struct {
		Version  string            `json:"version"`
		Families []json.RawMessage `json:"families"`
	}
	if err := json.Unmarshal(data, &tb); err != nil {
		t.Fatalf("payload not json: %v", err)
	}
	if tb.Version != version || len(tb.Families) < 10 {
		t.Errorf("tables payload: version=%q families=%d", tb.Version, len(tb.Families))
	}
}

func TestEventsAccepted(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	body := bytes.NewBufferString(`[{"rid":"01J1","verdict":"allow"},{"rid":"01J2","verdict":"block"}]`)
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/v1/events", body)
	req.Header.Set("Authorization", "Bearer "+jwt)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusAccepted {
		t.Errorf("code = %d, want 202", resp.StatusCode)
	}
}

func TestEventsEnvelopeNormalisedWithRefererHost(t *testing.T) {
	ts, s := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	body := bytes.NewBufferString(`{"events":[{"rid":"01J9","ts":1760522400000,"ip":"198.51.100.7",` +
		`"ua":"Mozilla/5.0","path":"/a?x=1","method":"GET","verdict":"allow","mode":"monitor",` +
		`"source":"api","referer_host":"chatgpt.com","sample_rate":10}]}`)
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/v1/events", body)
	req.Header.Set("Authorization", "Bearer "+jwt)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if resp.StatusCode != http.StatusAccepted {
		t.Fatalf("code = %d, want 202", resp.StatusCode)
	}
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		for _, row := range s.Sink.Recent() {
			var m map[string]any
			if json.Unmarshal(row, &m) != nil || m["request_id"] != "01J9" {
				continue
			}
			if m["referer_host"] != "chatgpt.com" || m["sample_rate"] != float64(10) {
				t.Fatalf("referer_host/sample_rate lost: %s", row)
			}
			if _, raw := m["ip"]; raw || m["ip_prefix"] != "198.51.100.0/24" || m["route"] != "/a" {
				t.Fatalf("row not normalised: %s", row)
			}
			if m["site_id"] == "" {
				t.Fatalf("site_id not pinned to the license: %s", row)
			}
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("event never reached the sink")
}

// ---- layer 4-5 wiring -------------------------------------------------

// fakeRepKV serves a fixed reputation for every key.
type fakeRepKV struct{ value string }

func (f fakeRepKV) Get(context.Context, string) (string, bool, error) {
	return f.value, f.value != "", nil
}

func TestDecideHoneypotHitRaisesScore(t *testing.T) {
	ts, s := testServer(t)
	s.Behaviour = behaviour.NewMemory()
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	body := map[string]any{
		"site": "site_dev", "ip": "84.112.33.9", "method": "GET", "path": "/.env",
		"ua":  "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		"hdr": [][]string{{"accept", "text/html"}, {"accept-language", "de-AT"}},
	}
	out, code := postDecide(t, ts, jwt, body)
	if code != http.StatusOK {
		t.Fatalf("status = %d, want 200", code)
	}
	if out.Score < score.WHoneypot {
		t.Errorf("honeypot hit scored %d, want >= %d", out.Score, score.WHoneypot)
	}
}

func TestDecideJA4RotationRaisesScore(t *testing.T) {
	ts, s := testServer(t)
	s.JA4 = ja4.NewMemory()
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	fp := "t13d1516h2_rotating_aaaaaaaaaaaa"
	newBody := func(ua string) map[string]any {
		return map[string]any{
			"site": "site_dev", "ip": "84.112.33.10", "method": "GET", "path": "/blog/x",
			"ua": ua, "ja4": fp,
			"hdr": [][]string{{"accept", "text/html"}, {"accept-language", "de-AT"}},
		}
	}
	var out DecideResponse
	for i := range ja4.RotationThreshold + 2 {
		out, _ = postDecide(t, ts, jwt, newBody(fmt.Sprintf("Mozilla/5.0 Chrome/%d.0 Safari/537.36", 120+i)))
	}
	if out.Score < score.WJA4Rotation {
		t.Errorf("rotating UAs on one ja4 scored %d, want >= %d", out.Score, score.WJA4Rotation)
	}
}

func TestDecideReputationRaisesScoreAndStaysOptional(t *testing.T) {
	jwt := ""
	body := map[string]any{
		"site": "site_dev", "ip": "84.112.33.11", "method": "GET", "path": "/blog/x",
		"ua":  "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		"hdr": [][]string{{"accept", "text/html"}, {"accept-language", "de-AT"}},
	}

	// Baseline: no reputation client at all.
	tsPlain, _ := testServer(t)
	jwt, _ = getLicense(t, tsPlain, "fp_test_dev")
	plain, _ := postDecide(t, tsPlain, jwt, body)

	// Same request with a bad-reputation prefix scores higher.
	tsRep, sRep := testServer(t)
	sRep.Reputation = reputation.New(fakeRepKV{value: "90"})
	jwt, _ = getLicense(t, tsRep, "fp_test_dev")
	bad, _ := postDecide(t, tsRep, jwt, body)

	if bad.Score <= plain.Score {
		t.Errorf("bad reputation scored %d, want more than the %d baseline", bad.Score, plain.Score)
	}
}

func TestDecideLateLayersSkippedForIdentifiedBots(t *testing.T) {
	ts, s := testServer(t)
	s.Behaviour = behaviour.NewMemory()
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	// A verified Googlebot resolves at layer 1, so the honeypot path must not
	// change its identity or verdict: cost ordering means later layers never run.
	out, _ := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "66.249.66.1", "method": "GET", "path": "/.env",
		"ua": "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
	})
	if out.Family != "google:googlebot" || !out.Verified {
		t.Errorf("identified bot changed identity: %+v", out)
	}
}

// ---- client challenge --------------------------------------------------

// unsureBody is a request shaped like the traffic the challenge exists for:
// a browser user agent from a datacenter network with none of the headers a
// real browser sends, which scores in the 20-60 unsure band.
func unsureBody(ip string) map[string]any {
	return map[string]any{
		"site": "site_dev", "ip": ip, "method": "GET", "path": "/blog/x",
		"ua":  "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36",
		"hdr": [][]string{{"accept", "*/*"}},
	}
}

// challengePolicy is the default policy plus the opt-in challenge on /blog/*.
func challengePolicy(site string) *policy.Policy {
	p := policy.Default(site)
	p.Challenge = &policy.ChallengeConfig{
		Enabled: true, Difficulty: 8, Routes: []string{"/blog/*"},
	}
	return p
}

func TestChallengeIssuedOnlyForUnsureTrafficOnEnabledRoutes(t *testing.T) {
	ts, s := testServer(t)
	s.Policies.Seed("site_dev", challengePolicy("site_dev"), time.Minute)
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	// Unsure traffic on a challenged route: a raw tool UA with no headers
	// lands in the unsure band.
	unsure := unsureBody("95.216.44.20")
	out, _ := postDecide(t, ts, jwt, unsure)
	if out.Band() != "unsure" {
		t.Fatalf("fixture must land in the unsure band, got score %d (%+v)", out.Score, out)
	}
	if !out.ChallengeRequired || out.Challenge == "" {
		t.Fatalf("unsure traffic on /blog/* must be challenged, got %+v", out)
	}
	if out.ChallengeDifficulty != 8 {
		t.Errorf("difficulty = %d, want the policy's 8", out.ChallengeDifficulty)
	}

	// The same request off the configured routes is never challenged.
	off := map[string]any{}
	for k, v := range unsure {
		off[k] = v
	}
	off["path"] = "/pricing"
	if out, _ := postDecide(t, ts, jwt, off); out.ChallengeRequired {
		t.Errorf("a route outside challenge.routes must not be challenged, got %+v", out)
	}
}

func TestChallengeNeverIssuedWhenPolicyDisablesIt(t *testing.T) {
	ts, _ := testServer(t) // default policy: no challenge block at all
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	out, _ := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "84.112.33.21", "method": "GET", "path": "/blog/x",
		"ua": "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101", "hdr": [][]string{{"accept", "*/*"}},
	})
	if out.ChallengeRequired || out.Challenge != "" {
		t.Errorf("challenge is opt-in and must stay off by default, got %+v", out)
	}
}

func TestSolvedChallengeLowersTheScore(t *testing.T) {
	ts, s := testServer(t)
	s.Policies.Seed("site_dev", challengePolicy("site_dev"), time.Minute)
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	body := unsureBody("95.216.44.22")
	first, _ := postDecide(t, ts, jwt, body)
	if first.Challenge == "" {
		t.Fatalf("the fixture must be challenged before it can be solved, got %+v", first)
	}

	token := first.Challenge + "." + challenge.Solve(challenge.Nonce(first.Challenge), first.ChallengeDifficulty)
	body["tok"] = token
	solved, _ := postDecide(t, ts, jwt, body)

	if solved.Score >= first.Score {
		t.Errorf("a solved challenge must lower the score: %d -> %d", first.Score, solved.Score)
	}
	if solved.ChallengeRequired {
		t.Error("a client that solved the challenge must not be asked again")
	}
}

func TestInvalidChallengeTokenFailsOpen(t *testing.T) {
	ts, s := testServer(t)
	s.Policies.Seed("site_dev", challengePolicy("site_dev"), time.Minute)
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	out, code := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "84.112.33.23", "method": "GET", "path": "/blog/x",
		"ua":  "Mozilla/5.0 (X11; Linux x86_64) Gecko/20100101",
		"hdr": [][]string{{"accept", "*/*"}}, "tok": "garbage.token.here",
	})
	// A forged token is treated as no token at all — never as a block.
	if code != http.StatusOK {
		t.Fatalf("status = %d, want 200", code)
	}
	if out.Verdict == "block" {
		t.Errorf("a bad token must not block the request, got %+v", out)
	}
}

// Band mirrors the scorer's confidence bands, for readable assertions.
func (r DecideResponse) Band() string {
	switch {
	case r.Score < 20:
		return "human"
	case r.Score < 60:
		return "unsure"
	case r.Score < 85:
		return "likely_automation"
	default:
		return "confirmed"
	}
}

func TestRoutePathStripsTheQuery(t *testing.T) {
	cases := map[string]string{
		"/pricing":           "/pricing",
		"/pricing?ref=x":     "/pricing",
		"/blog/post?a=1&b=2": "/blog/post",
		"?only=query":        "/",
		"":                   "/",
	}
	for in, want := range cases {
		if got := routePath(in); got != want {
			t.Errorf("routePath(%q) = %q, want %q", in, got, want)
		}
	}
}

func TestPolicyRoutesMatchDespiteAQueryString(t *testing.T) {
	ts, _ := testServer(t)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	// The default policy enforces a block on /blog/* for AI training; a query
	// string must not let a verified GPTBot slip past it.
	out, _ := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "20.171.206.9", "method": "GET", "path": "/blog/x?utm=1",
		"ua": "Mozilla/5.0 (compatible; GPTBot/1.1; +https://openai.com/gptbot)",
	})
	if out.Verdict != "block" {
		t.Errorf("GPTBot on /blog/x?utm=1 got %q, want block", out.Verdict)
	}
}

func TestHealthzIsReadableCrossOrigin(t *testing.T) {
	ts, _ := testServer(t)
	resp, err := http.Get(ts.URL + "/healthz")
	if err != nil {
		t.Fatal(err)
	}
	resp.Body.Close()
	if got := resp.Header.Get("Access-Control-Allow-Origin"); got != "*" {
		t.Errorf("healthz CORS = %q, want *", got)
	}

	// The decision endpoints stay closed to browsers.
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/v1/decide", nil)
	resp2, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	resp2.Body.Close()
	if got := resp2.Header.Get("Access-Control-Allow-Origin"); got != "" {
		t.Errorf("/v1/decide must not send CORS headers, got %q", got)
	}
}
