package policy

import (
	"encoding/json"
	"os"
	"testing"
)

// The SDKs' shared path vectors (packages/testdata/paths.json on the SDK
// branch, copied here until both are on main). Decide must normalise exactly
// like the SDKs, and normalising an already normalised path changes nothing.
func TestNormalizePathMatchesSDKVectors(t *testing.T) {
	data, err := os.ReadFile("testdata/paths.json")
	if err != nil {
		t.Fatal(err)
	}
	var doc struct {
		Normalize []struct{ Name, In, Want string }
		Routes    []struct {
			Patterns []string
			Path     string
			Want     bool
		}
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		t.Fatal(err)
	}
	if len(doc.Normalize) < 40 {
		t.Fatalf("only %d vectors", len(doc.Normalize))
	}
	for _, v := range doc.Normalize {
		if got := NormalizePath(v.In); got != v.Want {
			t.Errorf("%s: NormalizePath(%q) = %q, want %q", v.Name, v.In, got, v.Want)
		}
		if again := NormalizePath(v.Want); again != v.Want {
			t.Errorf("%s: not idempotent: %q -> %q", v.Name, v.Want, again)
		}
	}
	// The SDK routes filter and decide's default (case-insensitive) rules agree.
	var p *Policy
	for _, r := range doc.Routes {
		got := false
		for _, pat := range r.Patterns {
			got = got || p.MatchPath(pat, NormalizePath(r.Path))
		}
		if got != r.Want {
			t.Errorf("routes %v on %q = %v, want %v", r.Patterns, r.Path, got, r.Want)
		}
	}
}

func TestNormalizePath(t *testing.T) {
	cases := map[string]string{
		"":                     "/",
		"/":                    "/",
		"/blog/x":              "/blog/x",
		"/blog/x?a=1":          "/blog/x",
		"/blog/x#frag":         "/blog/x",
		"/%62log/x":            "/blog/x",
		"/%62LOG/%78":          "/bLOG/x",
		"//blog///x":           "/blog/x",
		"/x/../blog/y":         "/blog/y",
		"/./blog/./y":          "/blog/y",
		"/blog/%2e%2e/admin":   "/admin",
		"/../../etc":           "/etc",
		"/blog/":               "/blog/",
		"/blog/x/..":           "/blog/",
		"/a%2Fb":               "/a%2Fb",
		"/a%2fb":               "/a%2Fb",
		"/a%5cb":               "/a\\b",
		"/a%3Fb":               "/a%3Fb",
		"/a%00b":               "/a%00b",
		"/a%25b":               "/a%25b",
		"/a%zzb":               "/a%zzb",
		"/a%4":                 "/a%4",
		"blog/x":               "/blog/x",
		"/caf%C3%A9":           "/café",
		"/blog/x/?q=/../admin": "/blog/x/",
	}
	for in, want := range cases {
		if got := NormalizePath(in); got != want {
			t.Errorf("NormalizePath(%q) = %q, want %q", in, got, want)
		}
	}
}

func TestMatchPatternFold(t *testing.T) {
	cases := []struct {
		pattern, path string
		want          bool
	}{
		{"/blog/*", "/BLOG/x", true},
		{"/blog/*", "/Blog", true},
		{"/blog/*", "/BLOGroll", false},
		{"/Pricing", "/pricing", true},
		{"/pricing", "/pricing/x", false},
		{"/blog/*", "/bl", false},
	}
	for _, c := range cases {
		if got := MatchPatternFold(c.pattern, c.path); got != c.want {
			t.Errorf("MatchPatternFold(%q, %q) = %v, want %v", c.pattern, c.path, got, c.want)
		}
	}
}

// Regression (audit M2): encoded, doubled-slash, dotted and upper-case
// spellings of a protected path must hit the same route rule.
func TestRouteRuleCannotBeDodgedBySpelling(t *testing.T) {
	p := Default("s")
	for _, raw := range []string{"/blog/x", "/%62log/x", "/BLOG/x", "//blog//x", "/x/../blog/x", "/blog/./x?y=1"} {
		d := p.Decide(NormalizePath(raw), "ai_training", "openai:gptbot")
		if d.Mode != "enforce" || d.Rule != "route:/blog/*:ai_training" {
			t.Errorf("%q: got %+v, want the /blog/* enforce rule", raw, d)
		}
	}
	p.CaseSensitivePaths = true
	if d := p.Decide(NormalizePath("/BLOG/x"), "ai_training", ""); d.Rule == "route:/blog/*:ai_training" {
		t.Errorf("case_sensitive_paths: /BLOG/x must not match /blog/*, got %+v", d)
	}
}

func TestChallengeRoutesUseNormalisedFoldedPath(t *testing.T) {
	p := &Policy{Challenge: &ChallengeConfig{Enabled: true, Routes: []string{"/blog/*"}}}
	if on, _ := p.ChallengeFor(NormalizePath("/%42log/a")); !on {
		t.Error("an encoded, upper-case spelling must still be challenged")
	}
}

func BenchmarkNormalizePathClean(b *testing.B) {
	for i := 0; i < b.N; i++ {
		NormalizePath("/blog/post-1?utm=x")
	}
}
