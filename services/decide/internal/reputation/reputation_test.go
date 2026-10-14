package reputation

import (
	"context"
	"errors"
	"net/netip"
	"strconv"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

// fakeKV is an in-memory KV that counts lookups, so the tests can assert the
// per-key cache actually spares Redis.
type fakeKV struct {
	values map[string]int
	err    error
	gets   int
}

func (f *fakeKV) Get(_ context.Context, key string) (string, bool, error) {
	f.gets++
	if f.err != nil {
		return "", false, f.err
	}
	v, ok := f.values[key]
	if !ok {
		return "", false, nil
	}
	return strconv.Itoa(v), true, nil
}

func TestIPKeyTruncatesToPrefix(t *testing.T) {
	v4 := netip.MustParseAddr("203.0.113.37")
	if got, want := IPKey(v4), "fp:rep:ip:203.0.113.0/24"; got != want {
		t.Errorf("IPKey(v4) = %q, want %q", got, want)
	}
	v6 := netip.MustParseAddr("2001:db8:1234:5678::1")
	if got, want := IPKey(v6), "fp:rep:ip:2001:db8:1234::/48"; got != want {
		t.Errorf("IPKey(v6) = %q, want %q", got, want)
	}
	if got := IPKey(netip.Addr{}); got != "" {
		t.Errorf("IPKey(invalid) = %q, want empty", got)
	}
}

func TestSignalsThresholds(t *testing.T) {
	ip := netip.MustParseAddr("203.0.113.37")
	cases := []struct {
		rep        int
		wantWeight int
	}{
		{0, 0},
		{39, 0},
		{40, score.WRepMedium},
		{69, score.WRepMedium},
		{70, score.WRepHigh},
		{100, score.WRepHigh},
	}
	for _, c := range cases {
		kv := &fakeKV{values: map[string]int{IPKey(ip): c.rep}}
		sigs := New(kv).Signals(context.Background(), ip, "")
		got := 0
		if len(sigs) > 0 {
			got = sigs[0].Weight
		}
		if got != c.wantWeight {
			t.Errorf("reputation %d → weight %d, want %d", c.rep, got, c.wantWeight)
		}
	}
}

func TestSignalsCombinesIPAndJA4Dimensions(t *testing.T) {
	ip := netip.MustParseAddr("198.51.100.9")
	fp := "t13d1516h2_abc_def"
	kv := &fakeKV{values: map[string]int{
		IPKey(ip):          80,
		"fp:rep:ja4:" + fp: 50,
	}}
	sigs := New(kv).Signals(context.Background(), ip, fp)
	if len(sigs) != 2 {
		t.Fatalf("want one signal per dimension, got %+v", sigs)
	}
	total := sigs[0].Weight + sigs[1].Weight
	if want := score.WRepHigh + score.WRepMedium; total != want {
		t.Errorf("combined weight = %d, want %d", total, want)
	}
}

func TestSignalsFailOpen(t *testing.T) {
	ip := netip.MustParseAddr("203.0.113.1")
	ctx := context.Background()

	// A nil client and a nil store both stay silent.
	var nilClient *Client
	if sigs := nilClient.Signals(ctx, ip, ""); sigs != nil {
		t.Errorf("nil client must produce no signals, got %+v", sigs)
	}
	if sigs := New(nil).Signals(ctx, ip, ""); sigs != nil {
		t.Errorf("nil store must produce no signals, got %+v", sigs)
	}

	// A failing store (Redis down) degrades to no signal, never an error.
	broken := &fakeKV{err: errors.New("redis down")}
	if sigs := New(broken).Signals(ctx, ip, ""); sigs != nil {
		t.Errorf("store error must produce no signals, got %+v", sigs)
	}

	// A missing key is simply unknown.
	empty := &fakeKV{values: map[string]int{}}
	if sigs := New(empty).Signals(ctx, ip, ""); sigs != nil {
		t.Errorf("missing key must produce no signals, got %+v", sigs)
	}
}

func TestLookupCachesPerKey(t *testing.T) {
	ip := netip.MustParseAddr("203.0.113.37")
	kv := &fakeKV{values: map[string]int{IPKey(ip): 90}}
	c := New(kv)

	for range 5 {
		if sigs := c.Signals(context.Background(), ip, ""); len(sigs) != 1 {
			t.Fatalf("expected a signal on every call, got %+v", sigs)
		}
	}
	if kv.gets != 1 {
		t.Errorf("store hit %d times, want 1 (the 60 s cache should absorb the rest)", kv.gets)
	}
}
