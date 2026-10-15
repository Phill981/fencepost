"""Export a fitted HistGradientBoostingClassifier to the JSON tree-ensemble
format decide's Go evaluator reads (services/decide/internal/model/ensemble.go),
and a reference evaluator for that format in numpy.

Format (format_version 1): trees as parallel arrays — feature, threshold,
left, right, value — with children numbered after their parent; a node goes
left when x[feature] <= threshold; leaves have left = right = -1.
score = round(100 * sigmoid(base_score + sum of leaf values)).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .features import FEATURE_NAMES, FEATURE_VERSION, NUM_FEATURES

FORMAT_NAME = "fencepost-tree-ensemble"
FORMAT_VERSION = 1
MAX_TREES = 500
MAX_DEPTH = 16


def _f32_exact(v: float) -> float:
    """Go stores thresholds as float32 and rejects any that change in the
    round trip. Features are integers, so snapping to float32 never moves a
    threshold across a feature value; fail loudly if one somehow would."""
    snapped = float(np.float32(v))
    if math.floor(v) != math.floor(snapped):
        raise ValueError(f"threshold {v} crosses an integer when stored as float32")
    return snapped


def _export_predictor(nodes: np.ndarray, column_map: list[int]) -> dict[str, list]:
    """Renumber one sklearn TreePredictor (structured node array) in preorder."""
    out: dict[str, list] = {"feature": [], "threshold": [], "left": [], "right": [], "value": []}

    def visit(i: int) -> int:
        me = len(out["feature"])
        for k in out:
            out[k].append(0)
        nd = nodes[i]
        if nd["is_leaf"]:
            out["left"][me] = out["right"][me] = -1
            out["value"][me] = float(nd["value"])
            return me
        if nd["is_categorical"]:
            raise ValueError("categorical splits are not supported by format v1")
        out["feature"][me] = int(column_map[int(nd["feature_idx"])])
        out["threshold"][me] = _f32_exact(float(nd["num_threshold"]))
        out["left"][me] = visit(int(nd["left"]))
        out["right"][me] = visit(int(nd["right"]))
        return me

    visit(0)
    return out


def export_hgb(clf: Any, *, columns: list[int] | None = None, meta: dict | None = None) -> dict:
    """Model dict for a fitted binary HistGradientBoostingClassifier.

    columns: the full-vector feature index of each training column (when the
    model was trained on a column subset, e.g. --drop-label-features).
    Uses sklearn internals (_predictors, _baseline_prediction); the round-trip
    test fails if a sklearn release changes them.
    """
    if list(getattr(clf, "classes_", [])) != [0, 1]:
        raise ValueError(f"need a binary classifier with classes [0, 1], got {clf.classes_}")
    columns = list(range(NUM_FEATURES)) if columns is None else list(columns)
    if clf.n_features_in_ != len(columns):
        raise ValueError("columns does not match the classifier's input width")
    trees = [_export_predictor(it[0].nodes, columns) for it in clf._predictors]
    if not trees or len(trees) > MAX_TREES:
        raise ValueError(f"{len(trees)} trees; decide accepts 1..{MAX_TREES}")
    base = float(np.ravel(clf._baseline_prediction)[0])
    return {
        "format": FORMAT_NAME,
        "format_version": FORMAT_VERSION,
        "feature_version": FEATURE_VERSION,
        "feature_names": list(FEATURE_NAMES),
        "base_score": base,
        "trees": trees,
        "meta": dict(meta or {}),
    }


def save(model: dict, path: str | Path) -> None:
    Path(path).write_text(json.dumps(model, separators=(",", ":")) + "\n")


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def tree_depth(t: dict) -> int:
    depth = [0] * len(t["left"])
    for i, (lft, rgt) in enumerate(zip(t["left"], t["right"], strict=True)):
        if lft >= 0:
            depth[lft] = depth[rgt] = depth[i] + 1
    return max(depth)


def predict_raw(model: dict, X: np.ndarray) -> np.ndarray:
    """Reference evaluator (same semantics as Go's Ensemble.Raw)."""
    X = np.asarray(X, dtype=np.float64)
    out = np.full(len(X), float(model["base_score"]))
    for t in model["trees"]:
        feat = np.asarray(t["feature"])
        thr = np.asarray(t["threshold"], dtype=np.float64)
        left = np.asarray(t["left"])
        right = np.asarray(t["right"])
        val = np.asarray(t["value"], dtype=np.float64)
        node = np.zeros(len(X), dtype=np.int64)
        for _ in range(MAX_DEPTH + 1):
            internal = left[node] >= 0
            if not internal.any():
                break
            go_left = X[np.arange(len(X)), feat[node]] <= thr[node]
            node = np.where(internal, np.where(go_left, left[node], right[node]), node)
        out += val[node]
    return out


def predict_score(model: dict, X: np.ndarray) -> np.ndarray:
    """0-100 like Go's Ensemble.Score (round half away from zero, as math.Round)."""
    p = 1.0 / (1.0 + np.exp(-predict_raw(model, X)))
    return np.clip(np.floor(100 * p + 0.5), 0, 100).astype(int)
