package api

import (
	"context"
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
	"github.com/fencepost-dev/fencepost/services/decide/internal/wba"
)

// wbaFixture starts a TLS key directory, a tables file whose ChatGPT-User
// family lists "wba" with that directory as its origin, and a decide server
// with WBA wired in. The key cache is primed unless prime is false.
func wbaFixture(t *testing.T, prime bool) (*httptest.Server, *Server, ed25519.PrivateKey, string, string) {
	t.Helper()
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	dir := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != wba.DirectoryPath {
			http.NotFound(w, r)
			return
		}
		fmt.Fprintf(w, `{"keys":[{"kty":"OKP","crv":"Ed25519","x":"%s"}]}`, base64.RawURLEncoding.EncodeToString(pub))
	}))
	t.Cleanup(dir.Close)
	origin, err := wba.NormalizeOrigin(dir.URL)
	if err != nil {
		t.Fatal(err)
	}

	botsPath := filepath.Join(t.TempDir(), "bots.json")
	bots := fmt.Sprintf(`{"version":"wba-test","families":[
	  {"id":"openai:chatgpt-user","operator":"OpenAI","name":"ChatGPT-User","purpose":"agent",
	   "ua_tokens":["ChatGPT-User"],"verify":["ip","wba"],"ip_ranges":["104.210.139.192/28"],
	   "wba_origins":["%s"]}],"search_engines":[]}`, origin)
	if err := os.WriteFile(botsPath, []byte(bots), 0o600); err != nil {
		t.Fatal(err)
	}
	store, err := tables.Load(botsPath, "")
	if err != nil {
		t.Fatal(err)
	}
	ts, s := testServer(t)
	s.Tables = store
	s.WBA = wba.NewService(store.Current, "")
	s.WBA.Store.Client = dir.Client()
	if prime {
		s.WBA.Store.Keys(origin)
		s.WBA.Store.Wait()
	}
	return ts, s, priv, wba.ThumbprintKey(pub), origin
}

// signedHdr returns the hdr pairs for a request to example.com/articles/1
// signed over "@authority" "@method" "@path" "signature-agent", with a fresh
// nonce per call.
func signedHdr(priv ed25519.PrivateKey, keyid, origin string) [][]string {
	now := time.Now().Unix()
	var nb [12]byte
	rand.Read(nb[:])
	params := fmt.Sprintf(`("@authority" "@method" "@path" "signature-agent");created=%d;expires=%d;keyid="%s";nonce="%s";alg="ed25519";tag="web-bot-auth"`,
		now, now+300, keyid, base64.RawURLEncoding.EncodeToString(nb[:]))
	base := "\"@authority\": example.com\n\"@method\": GET\n\"@path\": /articles/1\n" +
		"\"signature-agent\": \"" + origin + "\"\n\"@signature-params\": " + params
	sig := ed25519.Sign(priv, []byte(base))
	return [][]string{
		{"accept", "*/*"},
		{"signature-agent", `"` + origin + `"`},
		{"signature-input", "sig1=" + params},
		{"signature", "sig1=:" + base64.StdEncoding.EncodeToString(sig) + ":"},
	}
}

func signedBody(ip, ua string, hdr [][]string) map[string]any {
	return map[string]any{
		"site": "site_dev", "ip": ip, "method": "GET", "path": "/articles/1",
		"authority": "example.com", "ua": ua, "hdr": hdr,
	}
}

func TestDecideWBASignedAgentVerifiedFromNonRangeIP(t *testing.T) {
	ts, s, priv, kid, origin := wbaFixture(t, true)
	jwt, _ := getLicense(t, ts, "fp_test_dev")

	// Unsigned: ChatGPT-User UA from a Hetzner IP is an impersonator.
	out, _ := postDecide(t, ts, jwt, map[string]any{
		"site": "site_dev", "ip": "95.216.10.10", "method": "GET", "path": "/articles/1",
		"ua": "ChatGPT-User/1.0",
	})
	if out.Family != "spoofed:openai:chatgpt-user" || out.Verified {
		t.Fatalf("unsigned baseline: %+v", out)
	}

	// Signed: same IP, verified by signature.
	out, _ = postDecide(t, ts, jwt, signedBody("95.216.10.10", "ChatGPT-User/1.0", signedHdr(priv, kid, origin)))
	if !out.Verified || out.Family != "openai:chatgpt-user" {
		t.Errorf("signed agent: got %+v, want verified openai:chatgpt-user", out)
	}

	// Signed with a plain browser UA (ChatGPT agent): the signature alone names the family.
	out, _ = postDecide(t, ts, jwt, signedBody("84.112.33.7",
		"Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36", signedHdr(priv, kid, origin)))
	if !out.Verified || out.Family != "openai:chatgpt-user" {
		t.Errorf("signed browser-UA agent: got %+v", out)
	}

	got := s.checkWBA(context.Background(), &DecideRequest{Method: "GET", Path: "/articles/1", Authority: "example.com",
		Hdr: toPairs(signedHdr(priv, kid, origin))}, tables.Match{})
	if !got.Verified || got.Evidence != "wba:verified" {
		t.Errorf("checkWBA = %+v", got)
	}
}

func TestDecideWBAInvalidSignatureFailsOpen(t *testing.T) {
	ts, s, priv, kid, origin := wbaFixture(t, true)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	browser := "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"

	// Signed for example.com, presented for another host → invalid.
	body := signedBody("84.112.33.7", browser, signedHdr(priv, kid, origin))
	body["authority"] = "other.example"
	out, _ := postDecide(t, ts, jwt, body)
	if out.Verified || out.Family != "unknown" || out.Verdict != "allow" {
		t.Errorf("invalid signature must be ignored, not punished: %+v", out)
	}
	got := s.checkWBA(context.Background(), &DecideRequest{Method: "GET", Path: "/articles/1", Authority: "other.example",
		Hdr: toPairs(signedHdr(priv, kid, origin))}, tables.Match{})
	if got.Verified || got.Evidence != "wba:invalid" {
		t.Errorf("checkWBA = %+v, want wba:invalid", got)
	}

	// Invalid signature but the IP verifies: still verified by IP.
	body = signedBody("104.210.139.200", "ChatGPT-User/1.0", signedHdr(priv, kid, origin))
	body["authority"] = "other.example"
	out, _ = postDecide(t, ts, jwt, body)
	if !out.Verified || out.Family != "openai:chatgpt-user" {
		t.Errorf("invalid signature from a published range: %+v", out)
	}
}

func TestDecideWBAKeyCacheMissFailsOpenThenVerifies(t *testing.T) {
	ts, s, priv, kid, origin := wbaFixture(t, false)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	body := signedBody("95.216.10.10", "ChatGPT-User/1.0", signedHdr(priv, kid, origin))

	out, _ := postDecide(t, ts, jwt, body)
	if out.Verified {
		t.Errorf("first request (cold cache) must be evaluated without WBA: %+v", out)
	}
	s.WBA.Store.Wait()
	out, _ = postDecide(t, ts, jwt, body)
	if !out.Verified || out.Family != "openai:chatgpt-user" {
		t.Errorf("after the background fetch: %+v", out)
	}
}

func TestDecideWBAUntrustedOriginIgnored(t *testing.T) {
	ts, s, priv, kid, _ := wbaFixture(t, true)
	jwt, _ := getLicense(t, ts, "fp_test_dev")
	out, _ := postDecide(t, ts, jwt, signedBody("84.112.33.7", "Mozilla/5.0 Chrome/128.0",
		signedHdr(priv, kid, "https://not-allowlisted.example")))
	if out.Verified {
		t.Errorf("non-allowlisted origin verified: %+v", out)
	}
	if got := s.checkWBA(context.Background(), &DecideRequest{Method: "GET", Path: "/articles/1", Authority: "example.com",
		Hdr: toPairs(signedHdr(priv, kid, "https://not-allowlisted.example"))}, tables.Match{}); got.Evidence != "wba:untrusted_origin" {
		t.Errorf("evidence = %q", got.Evidence)
	}
}

func toPairs(h [][]string) [][2]string {
	out := make([][2]string, len(h))
	for i, kv := range h {
		out[i] = [2]string{kv[0], kv[1]}
	}
	return out
}
