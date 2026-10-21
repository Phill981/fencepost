package fencepost

import (
	"encoding/json"
	"net/http"
	"os"
	"regexp"
	"strings"
	"testing"
	"time"
)

type pathVectors struct {
	Normalize []struct {
		Name string `json:"name"`
		In   string `json:"in"`
		Want string `json:"want"`
	} `json:"normalize"`
	ReturnTo []struct {
		Name string `json:"name"`
		In   string `json:"in"`
		Want string `json:"want"`
	} `json:"returnTo"`
	Routes []struct {
		Patterns []string `json:"patterns"`
		Path     string   `json:"path"`
		Want     bool     `json:"want"`
	} `json:"routes"`
	HostileReturnTo string `json:"hostileReturnTo"`
}

func loadPathVectors(t *testing.T) pathVectors {
	t.Helper()
	raw, err := os.ReadFile("../testdata/paths.json")
	if err != nil {
		t.Fatal(err)
	}
	var v pathVectors
	if err := json.Unmarshal(raw, &v); err != nil {
		t.Fatal(err)
	}
	return v
}

func TestPathVectors(t *testing.T) {
	v := loadPathVectors(t)
	for _, c := range v.Normalize {
		if got := NormalizePath(c.In); got != c.Want {
			t.Errorf("normalize %s: %q -> %q, want %q", c.Name, c.In, got, c.Want)
		}
		if got := NormalizePath(NormalizePath(c.In)); got != c.Want {
			t.Errorf("normalize %s is not idempotent: %q", c.Name, got)
		}
	}
	for _, c := range v.ReturnTo {
		if got := safeReturnTo(c.In); got != c.Want {
			t.Errorf("returnTo %s: %q -> %q, want %q", c.Name, c.In, got, c.Want)
		}
	}
	for _, c := range v.Routes {
		if got := matchesRoute(NormalizePath(c.Path), c.Patterns); got != c.Want {
			t.Errorf("routes %v %q = %v, want %v", c.Patterns, c.Path, got, c.Want)
		}
	}
}

var cfgRe = regexp.MustCompile(`var c = (\{.*?\});\n`)

func challengeConfig(t *testing.T, page string) map[string]any {
	t.Helper()
	m := cfgRe.FindStringSubmatch(page)
	if m == nil {
		t.Fatalf("no config in page")
	}
	var cfg map[string]any
	if err := json.Unmarshal([]byte(m[1]), &cfg); err != nil {
		t.Fatal(err)
	}
	return cfg
}

func TestHostileReturnToStaysInTheScript(t *testing.T) {
	v := loadPathVectors(t)
	page, err := challengePage("t.x", 1, v.HostileReturnTo)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Count(page, "</script>") != 1 || strings.Count(page, "<script>") != 1 {
		t.Error("returnTo closed or opened a script element")
	}
	raw := cfgRe.FindStringSubmatch(page)[1]
	if strings.ContainsAny(raw, "<>&  ") {
		t.Errorf("config not script-safe: %s", raw)
	}
	if challengeConfig(t, page)["returnTo"] != v.HostileReturnTo {
		t.Error("returnTo does not round-trip")
	}
}

func TestChallengeNeverReturnsOffSite(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(challengeVerdict())
	c := newTestClient(t, a, Config{Mode: "enforce"})
	for _, target := range []string{"//evil.com", "//evil.com/x?y=1", "/%2F%2Fevil.com", "/%5C%5Cevil.com"} {
		rec, reached := serve(c, newReq("GET", target, "Mozilla/5.0", "Accept", "text/html"))
		if reached {
			t.Fatalf("%s: challenge not served", target)
		}
		rt, _ := challengeConfig(t, rec.Body.String())["returnTo"].(string)
		if strings.HasPrefix(rt, "//") || strings.HasPrefix(rt, `/\`) {
			t.Errorf("%s: returnTo %q leaves the site", target, rt)
		}
	}
}

func TestDecideGetsTheNormalisedPathAndRoutesMatchIt(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "allow", "ttl": 0})
	c := newTestClient(t, a, Config{Mode: "enforce", Routes: []string{"/blog/*"}})
	for _, target := range []string{"/%62log/x", "/BLOG/x", "//blog//x", "/a/../blog/x"} {
		serve(c, newReq("GET", target, "Mozilla/5.0"))
		if got := strings.ToLower(a.lastDecide(t).Path); got != "/blog/x" {
			t.Errorf("%s: decide path = %q", target, got)
		}
	}
	before := a.decideCalls.Load()
	serve(c, newReq("GET", "/blog%2Fx", "Mozilla/5.0"))
	if a.decideCalls.Load() != before {
		t.Error("/blog%2Fx is not under /blog/*")
	}
}

func TestSignedRequestSendsTheExactPath(t *testing.T) {
	a := newFakeAPI(t)
	a.verdict(map[string]any{"verdict": "allow", "ttl": 0})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	serve(c, newReq("GET", "/caf%C3%A9//x?q=1", "Bot/1.0",
		"Signature-Input", `sig1=("@authority");created=1`, "Signature", "sig1=:AAAA:"))
	if got := a.lastDecide(t).Path; got != "/caf%C3%A9//x?q=1" {
		t.Errorf("signed path = %q", got)
	}
}

func TestVerdictsAreCachedPerRoute(t *testing.T) {
	a := newFakeAPI(t)
	a.setDecide(func(req decideRequest) (int, any, time.Duration) {
		v := "allow"
		if strings.HasPrefix(req.Path, "/blog") {
			v = "block"
		}
		return 200, map[string]any{"verdict": v, "ttl": 60, "mode": "enforce"}, 0
	})
	c := newTestClient(t, a, Config{Mode: "enforce"})
	if rec, _ := serve(c, newReq("GET", "/", "Mozilla/5.0")); rec.Code != 200 {
		t.Fatalf("/ = %d", rec.Code)
	}
	if rec, _ := serve(c, newReq("GET", "/blog/x", "Mozilla/5.0")); rec.Code != http.StatusForbidden {
		t.Errorf("/blog/x reused the verdict for /: %d", rec.Code)
	}
	serve(c, newReq("POST", "/blog/x", "Mozilla/5.0"))
	serve(c, newReq("GET", "/blog/x?page=2", "Mozilla/5.0"))
	serve(c, newReq("GET", "/%62log/x", "Mozilla/5.0"))
	if n := a.decideCalls.Load(); n != 3 {
		t.Errorf("decide calls = %d, want 3 (/, GET /blog/x, POST /blog/x)", n)
	}
}
