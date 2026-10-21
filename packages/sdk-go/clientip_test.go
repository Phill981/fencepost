package fencepost

import (
	"encoding/json"
	"fmt"
	"net/http/httptest"
	"os"
	"reflect"
	"strings"
	"sync"
	"testing"
)

type ipVector struct {
	Name           string      `json:"name"`
	TrustedProxies []string    `json:"trustedProxies"`
	Peer           string      `json:"peer"`
	Headers        [][2]string `json:"headers"`
	Want           *string     `json:"want"`
	Warns          bool        `json:"warns"`
}

type ipVectors struct {
	Presets   map[string][]string `json:"presets"`
	Platforms map[string]string   `json:"platforms"`
	Cases     []ipVector          `json:"cases"`
}

func loadIPVectors(t *testing.T) ipVectors {
	t.Helper()
	raw, err := os.ReadFile("../testdata/client-ip.json")
	if err != nil {
		t.Fatal(err)
	}
	var v ipVectors
	if err := json.Unmarshal(raw, &v); err != nil {
		t.Fatal(err)
	}
	return v
}

func TestClientIPPresetsMatchSharedTable(t *testing.T) {
	v := loadIPVectors(t)
	if !reflect.DeepEqual(TrustPresets, v.Presets) {
		t.Errorf("TrustPresets = %v, want %v", TrustPresets, v.Presets)
	}
	if !reflect.DeepEqual(PlatformHeaders, v.Platforms) {
		t.Errorf("PlatformHeaders = %v, want %v", PlatformHeaders, v.Platforms)
	}
}

func TestPlatformRangesMatchSharedTable(t *testing.T) {
	raw, err := os.ReadFile("../testdata/platform-ranges.json")
	if err != nil {
		t.Fatal(err)
	}
	var shared struct {
		Platforms map[string]struct {
			Header string   `json:"header"`
			Ranges []string `json:"ranges"`
		} `json:"platforms"`
	}
	if err := json.Unmarshal(raw, &shared); err != nil {
		t.Fatal(err)
	}
	ranges := map[string][]string{}
	for name, p := range shared.Platforms {
		ranges[name] = p.Ranges
		if PlatformHeaders[name] != p.Header {
			t.Errorf("%s header = %q, want %q", name, PlatformHeaders[name], p.Header)
		}
	}
	if !reflect.DeepEqual(PlatformRanges, ranges) {
		t.Errorf("PlatformRanges = %v, want %v", PlatformRanges, ranges)
	}
	for name, list := range PlatformRanges {
		if bad := compileTrustedProxies(list).invalid; len(bad) > 0 {
			t.Errorf("%s: invalid ranges %v", name, bad)
		}
	}
}

func TestClientIPVectors(t *testing.T) {
	for _, tc := range loadIPVectors(t).Cases {
		t.Run(tc.Name, func(t *testing.T) {
			r := httptest.NewRequest("GET", "/", nil)
			r.RemoteAddr = tc.Peer
			for _, h := range tc.Headers {
				r.Header.Add(h[0], h[1])
			}
			var p ipPolicy
			if tc.TrustedProxies != nil {
				p.trust = compileTrustedProxies(tc.TrustedProxies)
			}
			got := extract(r, p).IP
			if got != *tc.Want {
				t.Errorf("ip = %q, want %q", got, *tc.Want)
			}
		})
	}
}

func TestClientIPWarnings(t *testing.T) {
	for _, tc := range loadIPVectors(t).Cases {
		if tc.TrustedProxies != nil {
			continue
		}
		t.Run(tc.Name, func(t *testing.T) {
			var mu sync.Mutex
			var logs []string
			c := New(Config{Logf: func(f string, a ...any) {
				mu.Lock()
				defer mu.Unlock()
				logs = append(logs, fmt.Sprintf(f, a...))
			}})
			defer c.Close()
			for range 2 {
				r := httptest.NewRequest("GET", "/", nil)
				r.RemoteAddr = tc.Peer
				for _, h := range tc.Headers {
					r.Header.Add(h[0], h[1])
				}
				serve(c, r)
			}
			mu.Lock()
			defer mu.Unlock()
			n := 0
			for _, l := range logs {
				if strings.Contains(l, "X-Forwarded-For") {
					n++
				}
			}
			if want := map[bool]int{true: 1, false: 0}[tc.Warns]; n != want {
				t.Errorf("X-Forwarded-For warnings = %d, want %d (%v)", n, want, logs)
			}
		})
	}
}

func TestTrustedProxiesConfigured(t *testing.T) {
	var logs []string
	var mu sync.Mutex
	c := New(Config{TrustedProxies: []string{"loopback", "nope"}, Logf: func(f string, a ...any) {
		mu.Lock()
		defer mu.Unlock()
		logs = append(logs, fmt.Sprintf(f, a...))
	}})
	defer c.Close()
	serve(c, newReq("GET", "/", "ua", "X-Forwarded-For", "203.0.113.9"))
	mu.Lock()
	defer mu.Unlock()
	joined := strings.Join(logs, "\n")
	if strings.Contains(joined, "X-Forwarded-For") {
		t.Errorf("configured trust must not warn about X-Forwarded-For: %s", joined)
	}
	if strings.Count(joined, `"nope"`) != 1 {
		t.Errorf("invalid entry must be reported once: %s", joined)
	}
}
