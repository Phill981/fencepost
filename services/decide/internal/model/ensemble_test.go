package model

import (
	"encoding/json"
	"math"
	"math/rand/v2"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/score"
)

func names() []string { return Names[:] }

func modelJSON(base float64, trees []fileTree, mut func(m map[string]any)) []byte {
	m := map[string]any{
		"format": FormatName, "format_version": FormatVersion, "feature_version": FeatureVersion,
		"feature_names": names(), "base_score": base, "trees": trees,
		"meta": map[string]any{"model_id": "test-model", "synthetic": true},
	}
	if mut != nil {
		mut(m)
	}
	b, _ := json.Marshal(m)
	return b
}

// handBuilt is a two-tree ensemble whose output is easy to compute by hand:
//
//	tree 0: rule_score <= 59.5 ? (id_spoofed <= 0.5 ? -2 : +3) : +1.5
//	tree 1: ua_raw_tool <= 0.5 ? -0.5 : +0.75
func handBuilt() []fileTree {
	return []fileTree{
		{
			Feature:   []int{FRuleScore, FIDSpoofed, 0, 0, 0},
			Threshold: []float64{59.5, 0.5, 0, 0, 0},
			Left:      []int{1, 3, -1, -1, -1},
			Right:     []int{2, 4, -1, -1, -1},
			Value:     []float64{0, 0, 1.5, -2, 3},
		},
		{
			Feature:   []int{FUARawTool, 0, 0},
			Threshold: []float64{0.5, 0, 0},
			Left:      []int{1, -1, -1},
			Right:     []int{2, -1, -1},
			Value:     []float64{0, -0.5, 0.75},
		},
	}
}

func TestEvaluatorHandBuilt(t *testing.T) {
	e, err := Parse(modelJSON(0.25, handBuilt(), nil))
	if err != nil {
		t.Fatal(err)
	}
	if e.ID != "test-model" || e.Trees() != 2 || e.Nodes() != 8 || e.MaxDepth != 2 {
		t.Fatalf("id=%s trees=%d nodes=%d depth=%d", e.ID, e.Trees(), e.Nodes(), e.MaxDepth)
	}
	cases := []struct {
		rule, spoof, raw float64
		wantRaw          float64
	}{
		{10, 0, 0, 0.25 - 2 - 0.5},
		{10, 1, 0, 0.25 + 3 - 0.5},
		{59.5, 0, 1, 0.25 - 2 + 0.75}, // threshold is inclusive on the left
		{60, 0, 1, 0.25 + 1.5 + 0.75},
		{100, 1, -1, 0.25 + 1.5 - 0.5},
	}
	for _, c := range cases {
		var v Vector
		v[FRuleScore], v[FIDSpoofed], v[FUARawTool] = c.rule, c.spoof, c.raw
		if got := e.Raw(&v); math.Abs(got-c.wantRaw) > 1e-12 {
			t.Errorf("%+v: raw = %v, want %v", c, got, c.wantRaw)
		}
		wantScore := int(math.Round(100 / (1 + math.Exp(-c.wantRaw))))
		if got := e.Score(&v); got != wantScore {
			t.Errorf("%+v: score = %d, want %d", c, got, wantScore)
		}
	}
}

func TestScoreClampsExtremes(t *testing.T) {
	leaf := func(v float64) []fileTree {
		return []fileTree{{Feature: []int{0}, Threshold: []float64{0}, Left: []int{-1}, Right: []int{-1}, Value: []float64{v}}}
	}
	var v Vector
	hi, _ := Parse(modelJSON(0, leaf(1e300), nil))
	lo, _ := Parse(modelJSON(0, leaf(-1e300), nil))
	if hi.Score(&v) != 100 || lo.Score(&v) != 0 {
		t.Errorf("hi=%d lo=%d", hi.Score(&v), lo.Score(&v))
	}
}

func TestModelIDFallsBackToHash(t *testing.T) {
	e, err := Parse(modelJSON(0, handBuilt(), func(m map[string]any) { delete(m, "meta") }))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.HasPrefix(e.ID, "sha256:") {
		t.Errorf("id = %q", e.ID)
	}
}

func TestValidationRejectsMalformed(t *testing.T) {
	deep := func(depth int) []fileTree {
		// A left-leaning chain: node 2k splits, children 2k+1 (next split) and 2k+2 (leaf).
		var tr fileTree
		for d := 0; d < depth; d++ {
			i := len(tr.Feature)
			tr.Feature = append(tr.Feature, 0, 0)
			tr.Threshold = append(tr.Threshold, 1, 0)
			tr.Left = append(tr.Left, i+2, -1)
			tr.Right = append(tr.Right, i+1, -1)
			tr.Value = append(tr.Value, 0, 1)
		}
		tr.Feature = append(tr.Feature, 0)
		tr.Threshold = append(tr.Threshold, 0)
		tr.Left = append(tr.Left, -1)
		tr.Right = append(tr.Right, -1)
		tr.Value = append(tr.Value, 2)
		return []fileTree{tr}
	}
	if _, err := Parse(modelJSON(0, deep(MaxDepth), nil)); err != nil {
		t.Fatalf("depth %d must be accepted: %v", MaxDepth, err)
	}
	many := make([]fileTree, MaxTrees+1)
	for i := range many {
		many[i] = handBuilt()[1]
	}
	tree := func(mut func(*fileTree)) []fileTree {
		ts := handBuilt()
		mut(&ts[0])
		return ts
	}
	cases := map[string][]byte{
		"not json":          []byte("{"),
		"trailing data":     append(modelJSON(0, handBuilt(), nil), []byte(" {}")...),
		"unknown field":     modelJSON(0, handBuilt(), func(m map[string]any) { m["extra"] = 1 }),
		"wrong format":      modelJSON(0, handBuilt(), func(m map[string]any) { m["format"] = "xgboost" }),
		"wrong format ver":  modelJSON(0, handBuilt(), func(m map[string]any) { m["format_version"] = 2 }),
		"wrong feature ver": modelJSON(0, handBuilt(), func(m map[string]any) { m["feature_version"] = 2 }),
		"names short":       modelJSON(0, handBuilt(), func(m map[string]any) { m["feature_names"] = names()[:5] }),
		"names reordered": modelJSON(0, handBuilt(), func(m map[string]any) {
			n := append([]string{}, names()...)
			n[0], n[1] = n[1], n[0]
			m["feature_names"] = n
		}),
		"no trees":         modelJSON(0, nil, nil),
		"too many trees":   modelJSON(0, many, nil),
		"too deep":         modelJSON(0, deep(MaxDepth+1), nil),
		"empty tree":       modelJSON(0, []fileTree{{}}, nil),
		"length mismatch":  modelJSON(0, tree(func(t *fileTree) { t.Value = t.Value[:4] }), nil),
		"feature oob":      modelJSON(0, tree(func(t *fileTree) { t.Feature[0] = NumFeatures }), nil),
		"feature negative": modelJSON(0, tree(func(t *fileTree) { t.Feature[1] = -1 }), nil),
		"child oob":        modelJSON(0, tree(func(t *fileTree) { t.Right[0] = 99 }), nil),
		"child backwards":  modelJSON(0, tree(func(t *fileTree) { t.Left[1] = 0 }), nil),
		"self loop":        modelJSON(0, tree(func(t *fileTree) { t.Left[1] = 1 }), nil),
		"half leaf":        modelJSON(0, tree(func(t *fileTree) { t.Right[2] = 4 }), nil),
		"shared child":     modelJSON(0, tree(func(t *fileTree) { t.Right[1] = 2 }), nil),
		"same children":    modelJSON(0, tree(func(t *fileTree) { t.Right[1] = 3 }), nil),
		"unreachable node": modelJSON(0, []fileTree{{Feature: []int{0, 0}, Threshold: []float64{0, 0}, Left: []int{-1, -1}, Right: []int{-1, -1}, Value: []float64{1, 2}}}, nil),
		"base not finite":  []byte(strings.Replace(string(modelJSON(0.5, handBuilt(), nil)), "0.5", "1e999", 1)),
		"huge threshold":   []byte(strings.Replace(string(modelJSON(0, handBuilt(), nil)), "59.5", "1e999", 1)),
	}
	for name, data := range cases {
		if _, err := Parse(data); err == nil {
			t.Errorf("%s: accepted, want rejection", name)
		}
	}
}

func TestLoadFileRejectsAtBootWithoutShadow(t *testing.T) {
	dir := t.TempDir()
	bad := filepath.Join(dir, "bad.json")
	os.WriteFile(bad, modelJSON(0, nil, nil), 0o600)
	if s := New(Config{ModelFile: bad}); s != nil {
		t.Errorf("bad model + logging off must yield nil shadow, got %+v", s)
	}
	s := New(Config{ModelFile: bad, Logging: true, Rate: 1})
	if s == nil || s.ens != nil {
		t.Fatalf("bad model + logging on: shadow=%v ens=%v", s, s != nil && s.ens != nil)
	}
	s.Close()
	if s := New(Config{ModelFile: filepath.Join(dir, "missing.json")}); s != nil {
		t.Error("missing model must yield nil shadow")
	}
}

// randomEnsemble builds n full trees of the given depth over random features.
func randomEnsemble(tb testing.TB, n, depth int) *Ensemble {
	r := rand.New(rand.NewPCG(1, 2))
	trees := make([]fileTree, n)
	for ti := range trees {
		var t fileTree
		// BFS numbering of a full binary tree: children of i are 2i+1, 2i+2.
		total := 1<<(depth+1) - 1
		for i := 0; i < total; i++ {
			if 2*i+2 < total {
				t.Feature = append(t.Feature, r.IntN(NumFeatures))
				t.Threshold = append(t.Threshold, float64(r.IntN(100))-0.5)
				t.Left = append(t.Left, 2*i+1)
				t.Right = append(t.Right, 2*i+2)
				t.Value = append(t.Value, 0)
			} else {
				t.Feature = append(t.Feature, 0)
				t.Threshold = append(t.Threshold, 0)
				t.Left = append(t.Left, -1)
				t.Right = append(t.Right, -1)
				t.Value = append(t.Value, r.NormFloat64()*0.1)
			}
		}
		trees[ti] = t
	}
	e, err := Parse(modelJSON(-0.3, trees, nil))
	if err != nil {
		tb.Fatal(err)
	}
	return e
}

func benchVector() Vector {
	var v Vector
	r := rand.New(rand.NewPCG(3, 4))
	for i := range v {
		v[i] = float64(r.IntN(100))
	}
	return v
}

var benchEnsembles = map[[2]int]*Ensemble{}

func benchScore(b *testing.B, trees, depth int) {
	// Cached: the benchmark function runs several times while b.N ramps up.
	e := benchEnsembles[[2]int{trees, depth}]
	if e == nil {
		e = randomEnsemble(b, trees, depth)
		benchEnsembles[[2]int{trees, depth}] = e
	}
	v := benchVector()
	b.ReportAllocs()
	b.ResetTimer()
	s := 0
	for i := 0; i < b.N; i++ {
		s += e.Score(&v)
	}
	_ = s
}

// Typical trainer output (max_iter 200, max_depth 6).
func BenchmarkScore200x6(b *testing.B) { benchScore(b, 200, 6) }

// Worst case the loader accepts for tree count with a moderate depth.
func BenchmarkScore500x8(b *testing.B) { benchScore(b, 500, 8) }

// Full trees at the maximum depth (131071 nodes each).
func BenchmarkScore10x16(b *testing.B) { benchScore(b, 10, 16) }

func BenchmarkBuild(b *testing.B) {
	o := &Obs{Result: score.Result{Score: 42, Family: "unknown", Evidence: []string{"ip:datacenter", "hdr:no_accept_language", "behaviour:no_assets"}},
		Hdr: [][2]string{{"accept", "*/*"}, {"user-agent", "x"}}, LateRan: true, JA4: true, RatePM: 40}
	b.ReportAllocs()
	for i := 0; i < b.N; i++ {
		_ = Build(o)
	}
}
