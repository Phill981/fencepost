package wba

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/fencepost-dev/fencepost/services/decide/internal/tables"
)

const testAgent = "https://chatgpt.com"

var t0 = time.Unix(1_700_000_000, 0)

// signedRequest builds a request signed over the standard WBA components
// ("@authority" "@method" "@path" "signature-agent"). The base is written
// out by hand here — independent of SignatureBase — so the end-to-end tests
// also check the base construction.
func signedRequest(t *testing.T, priv ed25519.PrivateKey, keyid string, created, expires int64) Request {
	t.Helper()
	params := fmt.Sprintf(`("@authority" "@method" "@path" "signature-agent");created=%d;expires=%d;keyid="%s";alg="ed25519";tag="web-bot-auth"`,
		created, expires, keyid)
	base := "\"@authority\": example.com\n" +
		"\"@method\": GET\n" +
		"\"@path\": /articles/1\n" +
		"\"signature-agent\": \"" + testAgent + "\"\n" +
		"\"@signature-params\": " + params
	sig := ed25519.Sign(priv, []byte(base))
	return Request{
		Method: "GET", Authority: "example.com", Path: "/articles/1",
		Headers: [][2]string{
			{"accept", "*/*"},
			{"signature-agent", `"` + testAgent + `"`},
			{"signature-input", "sig1=" + params},
			{"signature", "sig1=:" + base64.StdEncoding.EncodeToString(sig) + ":"},
		},
	}
}

type staticKeys struct {
	keys   map[string]ed25519.PublicKey
	status KeyStatus
}

func (s staticKeys) Keys(string) (map[string]ed25519.PublicKey, KeyStatus) {
	return s.keys, s.status
}

func newKey(t *testing.T) (ed25519.PublicKey, ed25519.PrivateKey, string) {
	t.Helper()
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	return pub, priv, ThumbprintKey(pub)
}

func verifierFor(pub ed25519.PublicKey, kid string) *Verifier {
	return &Verifier{
		Keys: staticKeys{keys: map[string]ed25519.PublicKey{kid: pub}, status: KeysHit},
		Now:  func() time.Time { return t0 },
	}
}

// ---- structured fields ----

func TestParseSignatureInputDictionary(t *testing.T) {
	d, err := ParseDictionary(`sig1=("@authority" "signature-agent";key="sig1");created=1700000000;expires=1700000060;keyid="k-1";alg="ed25519";tag="web-bot-auth"`)
	if err != nil {
		t.Fatal(err)
	}
	m, ok := d.Get("sig1")
	if !ok || m.Inner == nil || len(m.Inner.Items) != 2 {
		t.Fatalf("member: %+v", m)
	}
	if m.Inner.Items[1].Value != "signature-agent" {
		t.Errorf("component 2 = %v", m.Inner.Items[1].Value)
	}
	if k, _ := m.Inner.Items[1].Params.Get("key"); k != "sig1" {
		t.Errorf("component key param = %v", k)
	}
	if c, _ := m.Inner.Params.Get("created"); c != int64(1700000000) {
		t.Errorf("created = %#v", c)
	}
	if tag, _ := m.Inner.Params.Get("tag"); tag != "web-bot-auth" {
		t.Errorf("tag = %v", tag)
	}
	ser, err := SerializeInnerList(*m.Inner)
	if err != nil {
		t.Fatal(err)
	}
	if want := `("@authority" "signature-agent";key="sig1");created=1700000000;expires=1700000060;keyid="k-1";alg="ed25519";tag="web-bot-auth"`; ser != want {
		t.Errorf("round trip:\n got %s\nwant %s", ser, want)
	}
}

func TestParseSignaturesMultipleLabels(t *testing.T) {
	in := `sig1=("@authority");created=1;keyid="a", sig2=("@method" "@path");created=2;keyid="b";tag="web-bot-auth",  orphan=();created=3`
	sig := `sig2=:AAEC:, sig1=:` + base64.StdEncoding.EncodeToString([]byte("hello")) + `:`
	sigs, err := ParseSignatures(in, sig)
	if err != nil {
		t.Fatal(err)
	}
	if len(sigs) != 2 {
		t.Fatalf("want 2 paired signatures (orphan dropped), got %d", len(sigs))
	}
	if sigs[0].Label != "sig1" || string(sigs[0].Sig) != "hello" {
		t.Errorf("sig1 = %+v", sigs[0])
	}
	if sigs[1].Label != "sig2" || len(sigs[1].Sig) != 3 || len(sigs[1].Components) != 2 {
		t.Errorf("sig2 = %+v", sigs[1])
	}
	if got := selectLabels(sigs); len(got) != 1 || got[0].Label != "sig2" {
		t.Errorf("tagged label should be preferred, got %+v", got)
	}
}

func TestParseMalformed(t *testing.T) {
	bad := []string{
		``,
		`sig1=("@authority"`,                 // unterminated inner list
		`sig1=("@authority");created=1,`,     // trailing comma
		`Sig1=("@authority")`,                // upper-case key
		`sig1=("@authority");keyid="a\x"`,    // bad escape
		`sig1=("@authority");created=1 sig2`, // missing comma
		`sig1=("@authority")("x")`,           // garbage after list
		`sig1=:not*base64:`,                  // bad byte sequence
		`sig1=("unterminated)`,               // unterminated string
	}
	for _, s := range bad {
		if _, err := ParseDictionary(s); err == nil {
			t.Errorf("ParseDictionary(%q) should fail", s)
		}
	}
	// Signature-Input members must be inner lists of strings.
	if _, err := ParseSignatures(`sig1="nope"`, `sig1=:AA==:`); err == nil {
		t.Error("non-list signature-input member should fail")
	}
	if _, err := ParseSignatures(`sig1=(@authority)`, `sig1=:AA==:`); err == nil {
		t.Error("token component should fail")
	}
	if _, err := ParseSignatures(`sig1=("@authority")`, `sig1="text"`); err == nil {
		t.Error("non-bytes signature should fail")
	}
}

// ---- signature base ----

func TestSignatureBaseHandComputed(t *testing.T) {
	sigs, err := ParseSignatures(
		`sig1=("@authority" "@method" "@path" "@query" "@target-uri" "signature-agent");created=1700000000;expires=1700000300;keyid="abc";alg="ed25519";tag="web-bot-auth"`,
		`sig1=:AA==:`)
	if err != nil {
		t.Fatal(err)
	}
	r := Request{
		Method: "GET", Authority: "Example.COM:443", Path: "/a/b?x=1&y=2",
		Headers: [][2]string{{"Signature-Agent", `  "https://chatgpt.com"  `}},
	}
	got, err := SignatureBase(r, sigs[0])
	if err != nil {
		t.Fatal(err)
	}
	want := `"@authority": example.com
"@method": GET
"@path": /a/b
"@query": ?x=1&y=2
"@target-uri": https://example.com/a/b?x=1&y=2
"signature-agent": "https://chatgpt.com"
"@signature-params": ("@authority" "@method" "@path" "@query" "@target-uri" "signature-agent");created=1700000000;expires=1700000300;keyid="abc";alg="ed25519";tag="web-bot-auth"`
	if got != want {
		t.Errorf("base mismatch:\n--- got\n%s\n--- want\n%s", got, want)
	}
}

func TestSignatureBaseFieldRules(t *testing.T) {
	r := Request{
		Method: "GET", Authority: "example.com", Path: "",
		Headers: [][2]string{
			{"x-multi", " a "}, {"X-Multi", "b"},
			{"signature-agent", `sig1="https://chatgpt.com", sig2="https://other.example"`},
		},
	}
	sigs, err := ParseSignatures(`sig1=("@path" "x-multi" "signature-agent";key="sig2");created=1`, `sig1=:AA==:`)
	if err != nil {
		t.Fatal(err)
	}
	got, err := SignatureBase(r, sigs[0])
	if err != nil {
		t.Fatal(err)
	}
	want := "\"@path\": /\n\"x-multi\": a, b\n\"signature-agent\";key=\"sig2\": \"https://other.example\"\n" +
		`"@signature-params": ("@path" "x-multi" "signature-agent";key="sig2");created=1`
	if got != want {
		t.Errorf("base mismatch:\n--- got\n%s\n--- want\n%s", got, want)
	}
	for _, in := range []string{
		`sig1=("x-absent");created=1`,      // field not forwarded
		`sig1=("@status");created=1`,       // response-only component
		`sig1=("x-multi";sf);created=1`,    // unsupported parameter
		`sig1=("@path" "@path");created=1`, // duplicate
		`sig1=("X-Multi");created=1`,       // upper-case field name
		`sig1=("@authority");created=1`,    // ok below, but authority removed
	} {
		sigs, err := ParseSignatures(in, `sig1=:AA==:`)
		if err != nil {
			t.Fatal(in, err)
		}
		rr := r
		rr.Authority = ""
		if _, err := SignatureBase(rr, sigs[0]); err == nil {
			t.Errorf("SignatureBase(%s) should fail", in)
		}
	}
}

// ---- end-to-end verification ----

func TestVerifyEndToEnd(t *testing.T) {
	pub, priv, kid := newKey(t)
	r := signedRequest(t, priv, kid, t0.Unix()-10, t0.Unix()+290)
	o := verifierFor(pub, kid).Verify(r)
	if o.Status != StatusValid {
		t.Fatalf("status = %v err = %v", o.Status, o.Err)
	}
	if o.Origin != testAgent || o.KeyID != kid || o.Label != "sig1" || o.Evidence() != "wba:verified" {
		t.Errorf("outcome = %+v", o)
	}
	// The hand-written base must equal SignatureBase's output.
	sigs, _ := ParseSignatures(mustHeader(r, "signature-input"), mustHeader(r, "signature"))
	base, err := SignatureBase(r, sigs[0])
	if err != nil || !ed25519.Verify(pub, []byte(base), sigs[0].Sig) {
		t.Errorf("SignatureBase disagrees with the hand-built base: %v", err)
	}
}

func mustHeader(r Request, name string) string {
	v, _ := r.header(name)
	return v
}

func TestVerifyRejectsExpiredAndFutureCreated(t *testing.T) {
	pub, priv, kid := newKey(t)
	v := verifierFor(pub, kid)
	cases := map[string]Request{
		"expired":        signedRequest(t, priv, kid, t0.Unix()-600, t0.Unix()-1),
		"future created": signedRequest(t, priv, kid, t0.Unix()+120, t0.Unix()+400),
	}
	for name, r := range cases {
		if o := v.Verify(r); o.Status != StatusInvalid {
			t.Errorf("%s: status = %v, want invalid", name, o.Status)
		}
	}
	// Within the 60 s skew is fine.
	if o := v.Verify(signedRequest(t, priv, kid, t0.Unix()+30, t0.Unix()+300)); o.Status != StatusValid {
		t.Errorf("created within skew: %v %v", o.Status, o.Err)
	}
}

func TestVerifyWrongKeyID(t *testing.T) {
	pub, priv, kid := newKey(t)
	other, _, otherKid := newKey(t)
	// Signed with keyid of a different key: unknown in the directory.
	r := signedRequest(t, priv, "not-a-thumbprint", t0.Unix(), t0.Unix()+60)
	if o := verifierFor(pub, kid).Verify(r); o.Status != StatusInvalid {
		t.Errorf("unknown keyid: status = %v", o.Status)
	}
	// keyid names a directory key that did not make the signature.
	r = signedRequest(t, priv, otherKid, t0.Unix(), t0.Unix()+60)
	if o := verifierFor(other, otherKid).Verify(r); o.Status != StatusInvalid {
		t.Errorf("mismatched key: status = %v", o.Status)
	}
}

func TestVerifyTamperedComponent(t *testing.T) {
	pub, priv, kid := newKey(t)
	v := verifierFor(pub, kid)
	tamper := map[string]func(*Request){
		"authority": func(r *Request) { r.Authority = "evil.example" },
		"path":      func(r *Request) { r.Path = "/articles/2" },
		"method":    func(r *Request) { r.Method = "POST" },
		"agent": func(r *Request) {
			for i := range r.Headers {
				if r.Headers[i][0] == "signature-agent" {
					r.Headers[i][1] = `"https://evil.example"`
				}
			}
		},
		"params": func(r *Request) {
			for i := range r.Headers {
				if r.Headers[i][0] == "signature-input" {
					r.Headers[i][1] = strings.Replace(r.Headers[i][1], "expires=", "expires=1", 1)
				}
			}
		},
	}
	for name, fn := range tamper {
		r := signedRequest(t, priv, kid, t0.Unix(), t0.Unix()+60)
		fn(&r)
		if o := v.Verify(r); o.Status != StatusInvalid {
			t.Errorf("tampered %s: status = %v, want invalid", name, o.Status)
		}
	}
}

func TestVerifyProfileRequirements(t *testing.T) {
	pub, priv, kid := newKey(t)
	v := verifierFor(pub, kid)

	// No signature headers at all.
	if o := v.Verify(Request{Method: "GET", Authority: "example.com"}); o.Status != StatusNone || o.Evidence() != "" {
		t.Errorf("unsigned: %+v", o)
	}

	sign := func(comps, params string, agent bool) Request {
		base := ""
		r := Request{Method: "GET", Authority: "example.com", Path: "/"}
		if agent {
			r.Headers = append(r.Headers, [2]string{"signature-agent", `"` + testAgent + `"`})
		}
		sigs, err := ParseSignatures("sig1=("+comps+")"+params, "sig1=:AA==:")
		if err != nil {
			t.Fatal(err)
		}
		base, err = SignatureBase(r, sigs[0])
		if err != nil {
			t.Fatal(err)
		}
		sig := ed25519.Sign(priv, []byte(base))
		r.Headers = append(r.Headers,
			[2]string{"signature-input", "sig1=(" + comps + ")" + params},
			[2]string{"signature", "sig1=:" + base64.StdEncoding.EncodeToString(sig) + ":"})
		return r
	}
	ok := fmt.Sprintf(`;created=%d;keyid="%s"`, t0.Unix(), kid)
	if o := v.Verify(sign(`"@authority" "signature-agent"`, ok, true)); o.Status != StatusValid {
		t.Fatalf("minimal profile should verify: %v %v", o.Status, o.Err)
	}
	bad := map[string]Request{
		"no @authority":         sign(`"signature-agent"`, ok, true),
		"agent not covered":     sign(`"@authority"`, ok, true),
		"no signature-agent":    sign(`"@authority"`, ok, false),
		"wrong tag only":        sign(`"@authority" "signature-agent"`, ok+`;tag="other"`, true),
		"wrong alg":             sign(`"@authority" "signature-agent"`, ok+`;alg="rsa-pss-sha512"`, true),
		"no created":            sign(`"@authority" "signature-agent"`, fmt.Sprintf(`;keyid="%s"`, kid), true),
		"stale without expires": sign(`"@authority" "signature-agent"`, fmt.Sprintf(`;created=%d;keyid="%s"`, t0.Unix()-3600, kid), true),
	}
	for name, r := range bad {
		if o := v.Verify(r); o.Status != StatusInvalid {
			t.Errorf("%s: status = %v, want invalid", name, o.Status)
		}
	}
}

func TestVerifySignatureAgentDictionaryForm(t *testing.T) {
	pub, priv, kid := newKey(t)
	params := fmt.Sprintf(`("@authority" "signature-agent";key="sig1");created=%d;keyid="%s";tag="web-bot-auth"`, t0.Unix(), kid)
	base := "\"@authority\": example.com\n\"signature-agent\";key=\"sig1\": \"" + testAgent + "\"\n\"@signature-params\": " + params
	r := Request{Method: "GET", Authority: "example.com", Headers: [][2]string{
		{"signature-agent", `sig1="` + testAgent + `"`},
		{"signature-input", "sig1=" + params},
		{"signature", "sig1=:" + base64.StdEncoding.EncodeToString(ed25519.Sign(priv, []byte(base))) + ":"},
	}}
	if o := verifierFor(pub, kid).Verify(r); o.Status != StatusValid || o.Origin != testAgent {
		t.Errorf("dictionary signature-agent: %v %v %s", o.Status, o.Err, o.Origin)
	}
}

func TestVerifyKeyStatusesMapToOutcomes(t *testing.T) {
	_, priv, kid := newKey(t)
	r := signedRequest(t, priv, kid, t0.Unix(), t0.Unix()+60)
	cases := map[KeyStatus]string{
		KeysMiss:       "wba:pending",
		KeysNegative:   "wba:keys_unavailable",
		KeysNotAllowed: "wba:untrusted_origin",
	}
	for st, ev := range cases {
		v := &Verifier{Keys: staticKeys{status: st}, Now: func() time.Time { return t0 }}
		if got := v.Verify(r).Evidence(); got != ev {
			t.Errorf("key status %v: evidence %q, want %q", st, got, ev)
		}
	}
}

// ---- JWK thumbprint ----

func TestThumbprintRFC7638(t *testing.T) {
	// RFC 8037 Appendix A.3: thumbprint of the RFC 8037 A.2 Ed25519 key.
	x := "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"
	if got, want := Thumbprint(x), "kPrK_qmxVWaYVA9wwBF6Iuo3vVzz7TxHCTwXBygrS4k"; got != want {
		t.Errorf("Thumbprint = %s, want %s", got, want)
	}
	// Independent RFC 7638 computation: required members, sorted keys
	// (encoding/json sorts map keys), no whitespace, SHA-256, base64url.
	pub, _, _ := newKey(t)
	xs := base64.RawURLEncoding.EncodeToString(pub)
	canon, _ := json.Marshal(map[string]string{"kty": "OKP", "x": xs, "crv": "Ed25519"})
	sum := sha256.Sum256(canon)
	if got, want := ThumbprintKey(pub), base64.RawURLEncoding.EncodeToString(sum[:]); got != want {
		t.Errorf("ThumbprintKey = %s, want %s", got, want)
	}
}

func TestParseDirectory(t *testing.T) {
	pub, _, kid := newKey(t)
	doc := fmt.Sprintf(`{"keys":[{"kty":"RSA","n":"x","e":"AQAB"},{"kty":"OKP","crv":"Ed25519","x":"%s","kid":"ignored"},{"kty":"OKP","crv":"Ed25519","x":"short"}]}`,
		base64.RawURLEncoding.EncodeToString(pub))
	keys, err := ParseDirectory([]byte(doc))
	if err != nil {
		t.Fatal(err)
	}
	if len(keys) != 1 || !keys[kid].Equal(pub) {
		t.Errorf("keys = %v", keys)
	}
	if _, err := ParseDirectory([]byte(`{"keys":[]}`)); err == nil {
		t.Error("empty directory should fail")
	}
}

// ---- KeyStore ----

type dirServer struct {
	*httptest.Server
	hits  atomic.Int32
	body  atomic.Value // string
	code  atomic.Int32
	delay time.Duration
}

func newDirServer(t *testing.T, pub ed25519.PublicKey) *dirServer {
	t.Helper()
	ds := &dirServer{}
	ds.body.Store(fmt.Sprintf(`{"keys":[{"kty":"OKP","crv":"Ed25519","x":"%s"}]}`, base64.RawURLEncoding.EncodeToString(pub)))
	ds.code.Store(200)
	ds.Server = httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		ds.hits.Add(1)
		if ds.delay > 0 {
			time.Sleep(ds.delay)
		}
		if r.URL.Path != DirectoryPath {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", "application/http-message-signatures-directory+json")
		w.WriteHeader(int(ds.code.Load()))
		w.Write([]byte(ds.body.Load().(string)))
	}))
	t.Cleanup(ds.Close)
	return ds
}

func (ds *dirServer) origin(t *testing.T) string {
	o, err := NormalizeOrigin(ds.URL)
	if err != nil {
		t.Fatal(err)
	}
	return o
}

func TestKeyStoreAllowlistEnforced(t *testing.T) {
	pub, _, _ := newKey(t)
	ds := newDirServer(t, pub)
	ks := NewKeyStore(func(o string) bool { return o == "https://allowed.example" })
	ks.Client = ds.Client()
	if _, st := ks.Keys(ds.origin(t)); st != KeysNotAllowed {
		t.Errorf("status = %v, want not allowed", st)
	}
	ks.Wait()
	if ds.hits.Load() != 0 {
		t.Errorf("a non-allowlisted origin was fetched %d times", ds.hits.Load())
	}
}

func TestKeyStoreMissThenHitThenRefresh(t *testing.T) {
	pub, _, kid := newKey(t)
	ds := newDirServer(t, pub)
	now := t0
	ks := NewKeyStore(func(string) bool { return true })
	ks.Client = ds.Client()
	ks.Now = func() time.Time { return now }
	origin := ds.origin(t)

	if _, st := ks.Keys(origin); st != KeysMiss {
		t.Fatalf("first lookup = %v, want miss", st)
	}
	ks.Keys(origin) // concurrent miss: deduplicated
	ks.Wait()
	keys, st := ks.Keys(origin)
	if st != KeysHit || !keys[kid].Equal(pub) {
		t.Fatalf("after fetch: %v %v", st, keys)
	}
	if ds.hits.Load() != 1 {
		t.Errorf("hits = %d, want 1 (dedup + cache)", ds.hits.Load())
	}
	// Within TTL: no refetch.
	now = now.Add(30 * time.Minute)
	ks.Keys(origin)
	ks.Wait()
	if ds.hits.Load() != 1 {
		t.Errorf("refetched within TTL")
	}
	// Past TTL: stale keys still served, refresh scheduled.
	now = now.Add(31 * time.Minute)
	if _, st := ks.Keys(origin); st != KeysHit {
		t.Errorf("stale lookup = %v, want hit", st)
	}
	ks.Wait()
	if ds.hits.Load() != 2 {
		t.Errorf("hits = %d, want 2 after TTL refresh", ds.hits.Load())
	}
}

func TestKeyStoreNegativeCache(t *testing.T) {
	pub, _, _ := newKey(t)
	ds := newDirServer(t, pub)
	ds.code.Store(500)
	now := t0
	ks := NewKeyStore(func(string) bool { return true })
	ks.Client = ds.Client()
	ks.Now = func() time.Time { return now }
	origin := ds.origin(t)

	ks.Keys(origin)
	ks.Wait()
	if _, st := ks.Keys(origin); st != KeysNegative {
		t.Fatalf("after failed fetch = %v, want negative", st)
	}
	now = now.Add(4 * time.Minute)
	ks.Keys(origin)
	ks.Wait()
	if ds.hits.Load() != 1 {
		t.Errorf("retried inside the negative TTL (hits %d)", ds.hits.Load())
	}
	ds.code.Store(200)
	now = now.Add(2 * time.Minute)
	ks.Keys(origin) // negative entry expired → refetch
	ks.Wait()
	if _, st := ks.Keys(origin); st != KeysHit {
		t.Errorf("after recovery = %v, want hit", st)
	}
}

func TestKeyStoreSizeCapAndRedirect(t *testing.T) {
	pub, _, _ := newKey(t)
	ds := newDirServer(t, pub)
	ds.body.Store(`{"keys":[],"pad":"` + strings.Repeat("a", DefaultMaxBytes) + `"}`)
	ks := NewKeyStore(func(string) bool { return true })
	ks.Client = ds.Client()
	ks.Keys(ds.origin(t))
	ks.Wait()
	if _, st := ks.Keys(ds.origin(t)); st != KeysNegative {
		t.Errorf("oversized directory: %v, want negative", st)
	}
}

func TestKeyStoreHotPathNeverBlocks(t *testing.T) {
	pub, _, _ := newKey(t)
	ds := newDirServer(t, pub)
	ds.delay = 500 * time.Millisecond
	ks := NewKeyStore(func(string) bool { return true })
	ks.Client = ds.Client()
	start := time.Now()
	_, st := ks.Keys(ds.origin(t))
	if el := time.Since(start); el > 50*time.Millisecond {
		t.Errorf("lookup blocked for %v", el)
	}
	if st != KeysMiss {
		t.Errorf("status = %v, want miss", st)
	}
	ks.Wait()
}

func TestKeyStoreMaxOrigins(t *testing.T) {
	pub, _, _ := newKey(t)
	ds := newDirServer(t, pub)
	ks := NewKeyStore(func(string) bool { return true })
	ks.Client = ds.Client()
	ks.MaxOrigins = 2
	ks.FetchTimeout = 200 * time.Millisecond
	// Unreachable origins fail fast and become negative entries.
	for _, o := range []string{"https://127.0.0.1:1", "https://127.0.0.1:2", ds.origin(t)} {
		ks.Keys(o)
		ks.Wait()
	}
	ks.mu.Lock()
	n := len(ks.entries)
	ks.mu.Unlock()
	if n > 2 {
		t.Errorf("entries = %d, want <= 2", n)
	}
	if _, st := ks.Keys(ds.origin(t)); st != KeysHit {
		t.Errorf("newest origin should be cached, got %v", st)
	}
}

// ---- registry ----

func TestRegistryAllowlistAndResolve(t *testing.T) {
	tb, err := tables.Parse([]byte(`{"version":"t1","families":[
	  {"id":"openai:gptbot","operator":"OpenAI","purpose":"training","verify":["ip","wba"],"ua_tokens":["GPTBot"]},
	  {"id":"openai:chatgpt-user","operator":"OpenAI","purpose":"agent","verify":["ip","wba"],"ua_tokens":["ChatGPT-User"]},
	  {"id":"x:bot","operator":"X","purpose":"search","verify":["ip"],"wba_origins":["https://x.example"]},
	  {"id":"y:bot","operator":"Y","purpose":"search","verify":["wba"],"wba_origins":["https://y.example/"]}
	]}`))
	if err != nil {
		t.Fatal(err)
	}
	reg := NewRegistry(func() *tables.Tables { return tb }, "https://extra.example, https://z.example=x:bot, http://insecure.example")
	allowed := map[string]bool{
		"https://chatgpt.com": true, "https://y.example": true, "https://extra.example": true,
		"https://z.example": true, "https://x.example": false, "http://insecure.example": false,
		"https://evil.example": false,
	}
	for o, want := range allowed {
		if got := reg.Allowed(o); got != want {
			t.Errorf("Allowed(%s) = %v, want %v", o, got, want)
		}
	}
	if c, _ := reg.Resolve("https://chatgpt.com", "openai:gptbot"); c.ID != "openai:gptbot" {
		t.Errorf("UA-claimed family should win, got %s", c.ID)
	}
	if c, _ := reg.Resolve("https://chatgpt.com", ""); c.ID != "openai:chatgpt-user" {
		t.Errorf("agent family should be the default, got %s", c.ID)
	}
	if c, _ := reg.Resolve("https://extra.example", ""); c.ID != "wba:extra.example" || c.Purpose != "agent" {
		t.Errorf("bare extra origin = %+v", c)
	}
	if c, _ := reg.Resolve("https://z.example", ""); c.ID != "x:bot" || c.Purpose != "search" {
		t.Errorf("mapped extra origin = %+v", c)
	}
}

// openAIDirectorySnapshot is https://chatgpt.com/.well-known/http-message-signatures-directory
// as served on 2026-10-15. It pins that ParseDirectory accepts the real
// shape (extra members, nbf/exp in seconds) and that OpenAI's kid is the
// RFC 7638 thumbprint the verifier keys on.
const openAIDirectorySnapshot = `{"keys":[{"crv":"Ed25519","kty":"OKP","x":"P_1c4SX6fCavDcq6FRegWcVvaOKsp_aXHPEN1FcKDIA","kid":"ArwjqcCqtA5oxEWkzXGC-To_0A9whHmajCHtfe8I9aY","use":"sig","nbf":1735689600,"exp":1792685600}],"signature_agent":"https://chatgpt.com","purpose":"ai"}`

func TestParseDirectoryOpenAISnapshot(t *testing.T) {
	keys, err := ParseDirectory([]byte(openAIDirectorySnapshot))
	if err != nil {
		t.Fatal(err)
	}
	if _, ok := keys["ArwjqcCqtA5oxEWkzXGC-To_0A9whHmajCHtfe8I9aY"]; !ok || len(keys) != 1 {
		t.Errorf("keys = %v, want OpenAI's published kid", keys)
	}
}

func TestDefaultOperatorOriginsAreBareHTTPS(t *testing.T) {
	if got := DefaultOperatorOrigins["openai"]; len(got) != 1 || got[0] != "https://chatgpt.com" {
		t.Errorf("openai default = %v, want [https://chatgpt.com] (verified 2026-10-15)", got)
	}
	for op, origins := range DefaultOperatorOrigins {
		if op != strings.ToLower(op) {
			t.Errorf("operator key %q must be lower case", op)
		}
		for _, o := range origins {
			if n, err := NormalizeOrigin(o); err != nil || n != o {
				t.Errorf("%s: origin %q is not a normalised https origin (%v)", op, o, err)
			}
		}
	}
}

func TestRegistryFamilyOriginsOverrideDefault(t *testing.T) {
	tb, err := tables.Parse([]byte(`{"version":"t1","families":[
	  {"id":"openai:chatgpt-user","operator":"OpenAI","purpose":"agent","verify":["ip","wba"],"ua_tokens":["ChatGPT-User"],"wba_origins":["https://agent.example"]}
	]}`))
	if err != nil {
		t.Fatal(err)
	}
	reg := NewRegistry(func() *tables.Tables { return tb }, "")
	if !reg.Allowed("https://agent.example") || reg.Allowed("https://chatgpt.com") {
		t.Errorf("explicit wba_origins must replace the operator default")
	}
}
