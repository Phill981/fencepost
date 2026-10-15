package model

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"os"
)

// Model file format ("fencepost-tree-ensemble", format_version 1). Written
// by services/trainer (fencepost-train), read here. A binary classifier as
// a sum of regression trees on the logit scale:
//
//	{
//	  "format": "fencepost-tree-ensemble",
//	  "format_version": 1,
//	  "feature_version": 1,
//	  "feature_names": ["rule_score", ...],      // must equal Names exactly
//	  "base_score": -0.42,                        // raw margin added to every sum
//	  "trees": [
//	    {"feature":   [0, -1, -1],                // split feature index per node
//	     "threshold": [59.5, 0, 0],               // go left when x[feature] <= threshold
//	     "left":      [1, -1, -1],                // child node index, -1 on leaves
//	     "right":     [2, -1, -1],
//	     "value":     [0, -1.3, 2.1]}             // leaf value (ignored on splits)
//	  ],
//	  "meta": {"model_id": "...", "synthetic": true, ...}   // free-form
//	}
//
// score = round(100 * sigmoid(base_score + Σ tree(x))), clamped to 0-100.
const (
	FormatName    = "fencepost-tree-ensemble"
	FormatVersion = 1

	MaxTrees     = 500
	MaxDepth     = 16 // edges from the root to the deepest leaf
	MaxNodes     = 1<<(MaxDepth+1) - 1
	MaxFileBytes = 64 << 20
)

type fileTree struct {
	Feature   []int     `json:"feature"`
	Threshold []float64 `json:"threshold"`
	Left      []int     `json:"left"`
	Right     []int     `json:"right"`
	Value     []float64 `json:"value"`
}

type fileModel struct {
	Format         string         `json:"format"`
	FormatVersion  int            `json:"format_version"`
	FeatureVersion int            `json:"feature_version"`
	FeatureNames   []string       `json:"feature_names"`
	BaseScore      float64        `json:"base_score"`
	Trees          []fileTree     `json:"trees"`
	Meta           map[string]any `json:"meta"`
}

// node is one flattened tree node, 16 bytes so a typical ensemble stays in
// L1/L2. Splits: go to left when x[feat] <= thr, else right (absolute
// indices into the shared nodes slice). Leaves: left < 0 and right indexes
// leaves (the float64 leaf values, read once per tree).
//
// thr is float32: every v1 feature is a small integer and trained
// thresholds sit between integers (x.5), so float32 compares exactly like
// the float64 the trainer used. The loader rejects any threshold that does
// not survive the float32 round trip unchanged.
type node struct {
	thr   float32
	feat  int32
	left  int32
	right int32
}

// Ensemble is a validated, immutable tree ensemble. Safe for concurrent use.
type Ensemble struct {
	base     float64
	roots    []int32
	nodes    []node
	leaves   []float64
	ID       string // meta.model_id, else sha256 prefix of the file
	MaxDepth int
	Meta     map[string]any
}

// Trees reports the number of trees.
func (e *Ensemble) Trees() int { return len(e.roots) }

// Nodes reports the total number of nodes.
func (e *Ensemble) Nodes() int { return len(e.nodes) }

// LoadFile reads and validates a model file.
func LoadFile(path string) (*Ensemble, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, MaxFileBytes+1))
	if err != nil {
		return nil, err
	}
	if len(data) > MaxFileBytes {
		return nil, fmt.Errorf("model file larger than %d bytes", MaxFileBytes)
	}
	return Parse(data)
}

// Parse decodes and validates a model. Any structural problem is an error:
// a model is used whole or not at all.
func Parse(data []byte) (*Ensemble, error) {
	var fm fileModel
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&fm); err != nil {
		return nil, fmt.Errorf("model: decode: %w", err)
	}
	if dec.More() {
		return nil, errors.New("model: trailing data after the JSON object")
	}
	if fm.Format != FormatName {
		return nil, fmt.Errorf("model: format %q, want %q", fm.Format, FormatName)
	}
	if fm.FormatVersion != FormatVersion {
		return nil, fmt.Errorf("model: format_version %d, want %d", fm.FormatVersion, FormatVersion)
	}
	if fm.FeatureVersion != FeatureVersion {
		return nil, fmt.Errorf("model: feature_version %d, this build has %d", fm.FeatureVersion, FeatureVersion)
	}
	if len(fm.FeatureNames) != NumFeatures {
		return nil, fmt.Errorf("model: %d feature names, want %d", len(fm.FeatureNames), NumFeatures)
	}
	for i, n := range fm.FeatureNames {
		if n != Names[i] {
			return nil, fmt.Errorf("model: feature %d is %q, want %q", i, n, Names[i])
		}
	}
	if !finite(fm.BaseScore) {
		return nil, errors.New("model: base_score is not finite")
	}
	if len(fm.Trees) == 0 {
		return nil, errors.New("model: no trees")
	}
	if len(fm.Trees) > MaxTrees {
		return nil, fmt.Errorf("model: %d trees, limit %d", len(fm.Trees), MaxTrees)
	}

	e := &Ensemble{base: fm.BaseScore, Meta: fm.Meta, roots: make([]int32, 0, len(fm.Trees))}
	total := 0
	for _, t := range fm.Trees {
		total += len(t.Feature)
	}
	if total > MaxTrees*MaxNodes {
		return nil, errors.New("model: too many nodes")
	}
	e.nodes = make([]node, 0, total)
	for ti, t := range fm.Trees {
		depth, err := validateTree(t)
		if err != nil {
			return nil, fmt.Errorf("model: tree %d: %w", ti, err)
		}
		e.MaxDepth = max(e.MaxDepth, depth)
		off := int32(len(e.nodes))
		e.roots = append(e.roots, off)
		for i := range t.Feature {
			if t.Left[i] < 0 {
				e.nodes = append(e.nodes, node{left: -1, right: int32(len(e.leaves))})
				e.leaves = append(e.leaves, t.Value[i])
				continue
			}
			e.nodes = append(e.nodes, node{
				feat: int32(t.Feature[i]), thr: float32(t.Threshold[i]),
				left: off + int32(t.Left[i]), right: off + int32(t.Right[i]),
			})
		}
	}

	if id, ok := fm.Meta["model_id"].(string); ok && id != "" && len(id) <= 128 {
		e.ID = id
	} else {
		sum := sha256.Sum256(data)
		e.ID = "sha256:" + hex.EncodeToString(sum[:6])
	}
	return e, nil
}

// validateTree checks one tree and returns its depth. Children must have a
// larger index than their parent (preorder/BFS numbering, which every
// exporter produces), which rules out cycles; every non-root node must have
// exactly one parent, which rules out shared or unreachable nodes. Together
// they make evaluation terminate in at most depth+1 steps.
func validateTree(t fileTree) (int, error) {
	n := len(t.Feature)
	if n == 0 {
		return 0, errors.New("empty tree")
	}
	if n > MaxNodes {
		return 0, fmt.Errorf("%d nodes, limit %d", n, MaxNodes)
	}
	if len(t.Threshold) != n || len(t.Left) != n || len(t.Right) != n || len(t.Value) != n {
		return 0, errors.New("feature/threshold/left/right/value lengths differ")
	}
	parents := make([]uint8, n)
	depth := make([]int, n)
	maxDepth := 0
	for i := 0; i < n; i++ {
		if i > 0 && parents[i] != 1 {
			return 0, fmt.Errorf("node %d has %d parents, want 1", i, parents[i])
		}
		l, r := t.Left[i], t.Right[i]
		if l == -1 && r == -1 {
			if !finite(t.Value[i]) {
				return 0, fmt.Errorf("leaf %d value not finite", i)
			}
			continue
		}
		if l <= i || r <= i || l >= n || r >= n || l == r {
			return 0, fmt.Errorf("node %d children (%d,%d) out of bounds", i, l, r)
		}
		if f := t.Feature[i]; f < 0 || f >= NumFeatures {
			return 0, fmt.Errorf("node %d feature index %d out of range [0,%d)", i, f, NumFeatures)
		}
		if !finite(t.Threshold[i]) {
			return 0, fmt.Errorf("node %d threshold not finite", i)
		}
		if float64(float32(t.Threshold[i])) != t.Threshold[i] {
			return 0, fmt.Errorf("node %d threshold %v is not exact in float32", i, t.Threshold[i])
		}
		for _, c := range [2]int{l, r} {
			parents[c]++
			if parents[c] > 1 {
				return 0, fmt.Errorf("node %d has more than one parent", c)
			}
			depth[c] = depth[i] + 1
			if depth[c] > MaxDepth {
				return 0, fmt.Errorf("depth exceeds %d", MaxDepth)
			}
			maxDepth = max(maxDepth, depth[c])
		}
	}
	return maxDepth, nil
}

func finite(f float64) bool { return !math.IsNaN(f) && !math.IsInf(f, 0) }

// Raw returns the margin (log-odds): base_score + Σ leaf values.
func (e *Ensemble) Raw(v *Vector) float64 {
	sum := e.base
	nodes := e.nodes
	for _, i := range e.roots {
		for {
			n := &nodes[i]
			if n.left < 0 {
				sum += e.leaves[n.right]
				break
			}
			if v[n.feat] <= float64(n.thr) {
				i = n.left
			} else {
				i = n.right
			}
		}
	}
	return sum
}

// Prob is sigmoid(Raw).
func (e *Ensemble) Prob(v *Vector) float64 { return sigmoid(e.Raw(v)) }

// Score maps the probability onto the rule score's 0-100 scale.
func (e *Ensemble) Score(v *Vector) int {
	s := int(math.Round(100 * e.Prob(v)))
	return min(max(s, 0), 100)
}

func sigmoid(x float64) float64 {
	if x >= 0 {
		return 1 / (1 + math.Exp(-x))
	}
	z := math.Exp(x)
	return z / (1 + z)
}
