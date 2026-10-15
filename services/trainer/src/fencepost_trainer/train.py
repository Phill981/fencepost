"""Train a shadow model and export it for decide (MODEL_FILE).

    uv run fencepost-train --clickhouse-url http://fp:fencepost@localhost:8123 \\
        --from 2026-10-01T00:00 --to 2026-10-15T00:00 --out model.json
    uv run fencepost-train --synthetic --out model.json      # pipeline test, no ClickHouse

Steps: load features rows → weak labels (labels.py) → hold out the LAST
--holdout-frac of the time range → fit sklearn HistGradientBoostingClassifier
on the labelled training rows, weighted by sample_rate → export the JSON tree
ensemble → evaluate on the held-out window (fencepost-eval's report).

The output is for SHADOW MODE ONLY. It is trained on weak labels that are
functions of the rule evidence; on lab/synthetic data it is a pipeline test
artefact with no detection value. See docs/adr/0003-ml-scoring.md for what
has to be true before any model may influence a verdict.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from . import SYNTHETIC_WARNING, WEAK_LABEL_WARNING, data, evaluate, export
from .features import FEATURE_NAMES, SCHEMA_HASH
from .labels import LABEL_FEATURES


def fit(
    ds: data.Dataset,
    *,
    weak_negatives: bool = True,
    ignore: frozenset[str] = frozenset(),
    drop_label_features: bool = False,
    max_iter: int = 100,
    max_depth: int = 6,
    learning_rate: float = 0.1,
    max_leaf_nodes: int = 31,
    seed: int = 0,
) -> tuple[HistGradientBoostingClassifier, list[int]]:
    """Fit on the labelled rows of ds. Returns (classifier, full-vector index per column)."""
    y, _ = ds.labels(weak_negatives=weak_negatives, ignore=ignore)
    lab = y >= 0
    if lab.sum() == 0 or len(set(y[lab].tolist())) < 2:
        got = {int(k): int(v) for k, v in zip(*np.unique(y[lab], return_counts=True), strict=True)}
        raise SystemExit(f"need both classes among labelled rows; got {got}")
    cols = [
        i for i, n in enumerate(FEATURE_NAMES) if not (drop_label_features and n in LABEL_FEATURES)
    ]
    clf = HistGradientBoostingClassifier(
        max_iter=max_iter,
        max_depth=max_depth,
        learning_rate=learning_rate,
        max_leaf_nodes=max_leaf_nodes,
        early_stopping=False,
        random_state=seed,
    )
    clf.fit(ds.X[lab][:, cols], y[lab], sample_weight=ds.weight[lab])
    return clf, cols


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="fencepost-train",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    evaluate.add_data_args(p)
    p.add_argument("--out", required=True, help="model.json to write")
    p.add_argument("--report", default="", help="also write the holdout report (JSON) here")
    p.add_argument("--holdout-frac", type=float, default=0.2, help="last fraction of time held out")
    p.add_argument(
        "--drop-label-features",
        action="store_true",
        help="train without the columns the labelling function reads (leakage check)",
    )
    p.add_argument("--max-iter", type=int, default=100)
    p.add_argument("--max-depth", type=int, default=6)
    p.add_argument("--max-leaf-nodes", type=int, default=31)
    p.add_argument("--learning-rate", type=float, default=0.1)
    args = p.parse_args(argv)
    weak = not args.no_weak_negatives
    ignore = evaluate.ignore_set(args)
    synthetic_data = args.synthetic or args.lab

    ds = evaluate.load_dataset(args)
    if len(ds) < 10:
        raise SystemExit(f"only {len(ds)} rows; nothing to train on")
    train, test, cutoff = data.time_split(ds, args.holdout_frac)
    clf, cols = fit(
        train,
        weak_negatives=weak,
        ignore=ignore,
        drop_label_features=args.drop_label_features,
        max_iter=args.max_iter,
        max_depth=args.max_depth,
        learning_rate=args.learning_rate,
        max_leaf_nodes=args.max_leaf_nodes,
        seed=args.seed,
    )

    y_train, src_train = train.labels(weak_negatives=weak, ignore=ignore)
    now = datetime.now(UTC)
    meta = {
        "trained_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "data_source": ds.source,
        "synthetic": synthetic_data,
        "train_range": [str(train.ts.min()) if len(train) else None, str(cutoff)],
        "holdout_range": [str(cutoff), str(test.ts.max()) if len(test) else None],
        "train_rows": len(train),
        "train_labelled": int((y_train >= 0).sum()),
        "label_sources": {k: v for k, v in sorted(_count(src_train).items())},
        "weak_negatives": weak,
        "negatives_ignore": sorted(ignore),
        "dropped_features": [FEATURE_NAMES[i] for i in range(len(FEATURE_NAMES)) if i not in cols],
        "params": {
            "max_iter": args.max_iter,
            "max_depth": args.max_depth,
            "max_leaf_nodes": args.max_leaf_nodes,
            "learning_rate": args.learning_rate,
        },
        "schema_hash": f"{SCHEMA_HASH:x}",
        "warning": SYNTHETIC_WARNING if synthetic_data else WEAK_LABEL_WARNING,
        "shadow_only": True,
    }
    model = export.export_hgb(clf, columns=cols, meta=meta)
    digest = hashlib.sha256(json.dumps(model["trees"]).encode()).hexdigest()[:8]
    model["meta"]["model_id"] = (
        f"fp-{'syn' if synthetic_data else 'weak'}-{now:%Y%m%d%H%M}-{digest}"
    )
    export.save(model, args.out)

    # Self-check: the exported file reproduces sklearn exactly.
    if len(train):
        sk = clf.predict_proba(train.X[:2000][:, cols])[:, 1]
        ours = 1 / (1 + np.exp(-export.predict_raw(model, train.X[:2000])))
        if not np.allclose(sk, ours, atol=1e-9):
            raise SystemExit("export round trip mismatch: exported model != sklearn model")

    depth = max(export.tree_depth(t) for t in model["trees"])
    sys.stderr.write(
        f"wrote {args.out}: {len(model['trees'])} trees, max depth {depth}, "
        f"model_id {model['meta']['model_id']}\n"
        f"train rows {len(train)} (labelled {int((y_train >= 0).sum())}), holdout rows {len(test)} "
        f"from {cutoff}\n"
    )
    if len(test):
        shadow = export.predict_score(model, test.X).astype(float)
        rep = evaluate.build_report(
            test, shadow, weak_negatives=weak, ignore=ignore, synthetic_data=synthetic_data
        )
        rep["model_id"] = model["meta"]["model_id"]
        rep["feature_importance_proxy"] = _split_counts(model)
        sys.stdout.write(evaluate.to_markdown(rep))
        if args.report:
            with open(args.report, "w") as f:
                json.dump(rep, f, indent=2, default=str)
    return 0


def _count(xs: list[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def _split_counts(model: dict) -> dict[str, int]:
    """How often each feature is split on (a crude importance proxy)."""
    c: dict[str, int] = {}
    for t in model["trees"]:
        for f, left in zip(t["feature"], t["left"], strict=True):
            if left >= 0:
                n = FEATURE_NAMES[f]
                c[n] = c.get(n, 0) + 1
    return dict(sorted(c.items(), key=lambda kv: -kv[1]))


if __name__ == "__main__":
    raise SystemExit(main())
