package ja4

import (
	"context"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

func TestMatchesRawToolSeed(t *testing.T) {
	var matched, unmatched int
	for _, fp := range rawToolSeed {
		if !MatchesRawToolSeed(fp) {
			t.Errorf("seed fingerprint %q must match its own seed list", fp)
		}
		matched++
	}
	if matched == 0 {
		t.Fatal("the seed list must not be empty")
	}
	for _, fp := range []string{"", "t13d1516h2_browserlike_0a1b2c3d4e5f"} {
		if MatchesRawToolSeed(fp) {
			t.Errorf("MatchesRawToolSeed(%q) = true, want false", fp)
		}
		unmatched++
	}
}

func TestSignalsEmptyFingerprint(t *testing.T) {
	if sigs := Signals("", Stats{DistinctUAs: 99}); sigs != nil {
		t.Errorf("a missing fingerprint must stay neutral, got %+v", sigs)
	}
}

func TestSignalsUARotation(t *testing.T) {
	fp := "t13d1516h2_8daaf6152771_02713d6af862"

	if sigs := Signals(fp, Stats{DistinctUAs: RotationThreshold}); weight(sigs, "ja4:ua_rotation") != 0 {
		t.Error("at the threshold the rotation signal must not fire yet")
	}
	sigs := Signals(fp, Stats{DistinctUAs: RotationThreshold + 1})
	if got := weight(sigs, "ja4:ua_rotation"); got != score.WJA4Rotation {
		t.Errorf("rotation weight = %d, want %d", got, score.WJA4Rotation)
	}
}

func TestSignalsRawToolShape(t *testing.T) {
	sigs := Signals(rawToolSeed[0]+"h2_abc_def", Stats{DistinctUAs: 1})
	if got := weight(sigs, "ja4:raw_tool_shape"); got != score.WJA4RawTool {
		t.Errorf("raw-tool weight = %d, want %d", got, score.WJA4RawTool)
	}
}

func TestMemoryCountsDistinctUAsPerFingerprint(t *testing.T) {
	ctx := context.Background()
	m := NewMemory()
	fp := "t13d1516h2_rotating_000000000000"

	for _, ua := range []string{"Chrome/1", "Chrome/2", "Chrome/3", "Chrome/1"} {
		m.Observe(ctx, fp, ua)
	}
	st := m.Observe(ctx, fp, "Chrome/4")
	if st.DistinctUAs != 4 {
		t.Errorf("DistinctUAs = %d, want 4 (repeats must not count twice)", st.DistinctUAs)
	}

	// A second fingerprint keeps its own tally.
	if other := m.Observe(ctx, "t13d1516h2_other_000000000000", "curl/8"); other.DistinctUAs != 1 {
		t.Errorf("unrelated fingerprint DistinctUAs = %d, want 1", other.DistinctUAs)
	}
}

func TestMemoryRotationProducesSignalEndToEnd(t *testing.T) {
	ctx := context.Background()
	m := NewMemory()
	fp := "t13d1516h2_rotator_111111111111"

	var st Stats
	for i := range RotationThreshold + 2 {
		st = m.Observe(ctx, fp, string(rune('a'+i))+"-agent")
	}
	if weight(Signals(fp, st), "ja4:ua_rotation") == 0 {
		t.Errorf("after %d distinct UAs the rotation signal must fire (stats %+v)",
			RotationThreshold+2, st)
	}
}

func weight(sigs []score.Signal, evidence string) int {
	for _, s := range sigs {
		if s.Evidence == evidence {
			return s.Weight
		}
	}
	return 0
}
