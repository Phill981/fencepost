// Command model-check validates a shadow-model file with the exact loader
// decide uses at boot, and optionally evaluates feature vectors with the Go
// evaluator. The trainer's tests call it to prove a file it exported is
// accepted and scores identically in Go and Python.
//
//	model-check -schema                     print {feature_version, feature_names, schema_hash}
//	model-check model.json                  validate; print a summary, exit 1 if rejected
//	model-check -eval model.json < x.jsonl  one JSON array of NumFeatures numbers per line →
//	                                        one {"raw":..,"prob":..,"score":..} per line
//	model-check -bench model.json < x.jsonl time Score over those vectors, print ns/op
package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"strconv"
	"testing"

	"github.com/fencepost-dev/fencepost/services/decide/internal/model"
)

func main() {
	schema := flag.Bool("schema", false, "print the feature schema and exit")
	eval := flag.Bool("eval", false, "evaluate JSON-lines feature vectors from stdin")
	bench := flag.Bool("bench", false, "time Score over JSON-lines feature vectors from stdin")
	flag.Parse()
	out := json.NewEncoder(os.Stdout)

	if *schema {
		out.Encode(map[string]any{
			"feature_version": model.FeatureVersion,
			"feature_names":   model.Names,
			"schema_hash":     strconv.FormatUint(model.SchemaHash(), 16),
		})
		return
	}
	if flag.NArg() != 1 {
		fmt.Fprintln(os.Stderr, "usage: model-check [-eval] model.json | model-check -schema")
		os.Exit(2)
	}
	ens, err := model.LoadFile(flag.Arg(0))
	if err != nil {
		out.Encode(map[string]any{"ok": false, "error": err.Error()})
		os.Exit(1)
	}
	if !*eval && !*bench {
		out.Encode(map[string]any{
			"ok": true, "model_id": ens.ID, "trees": ens.Trees(), "nodes": ens.Nodes(),
			"max_depth": ens.MaxDepth, "meta": ens.Meta,
		})
		return
	}
	sc := bufio.NewScanner(os.Stdin)
	sc.Buffer(make([]byte, 1<<20), 1<<20)
	line := 0
	var vecs []model.Vector
	for sc.Scan() {
		line++
		var xs []float64
		if err := json.Unmarshal(sc.Bytes(), &xs); err != nil || len(xs) != model.NumFeatures {
			fmt.Fprintf(os.Stderr, "line %d: want a JSON array of %d numbers\n", line, model.NumFeatures)
			os.Exit(1)
		}
		var v model.Vector
		copy(v[:], xs)
		if *bench {
			vecs = append(vecs, v)
			continue
		}
		out.Encode(map[string]any{"raw": ens.Raw(&v), "prob": ens.Prob(&v), "score": ens.Score(&v)})
	}
	if err := sc.Err(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if *bench && len(vecs) > 0 {
		res := testing.Benchmark(func(b *testing.B) {
			sum := 0
			for i := 0; i < b.N; i++ {
				sum += ens.Score(&vecs[i%len(vecs)])
			}
			_ = sum
		})
		out.Encode(map[string]any{
			"model_id": ens.ID, "trees": ens.Trees(), "nodes": ens.Nodes(), "vectors": len(vecs),
			"iterations": res.N, "ns_per_op": float64(res.T.Nanoseconds()) / float64(res.N),
			"allocs_per_op": res.AllocsPerOp(),
		})
	}
}
