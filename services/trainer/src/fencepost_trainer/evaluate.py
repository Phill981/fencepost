"""Shadow-mode evaluation: rules vs model vs weak labels.

    uv run fencepost-eval --clickhouse-url URL --from 2026-10-15T00:00 --to 2026-10-16T00:00
    uv run fencepost-eval --synthetic --model model.json

Uses the shadow_score decide logged next to each rule score. With --model
the scores are (re)computed offline with the reference evaluator, and when a
row also carries a logged shadow_score from the same model the two are
compared (a Go/Python parity check on real rows).

Every number here is computed on weak labels (labels.py) and, in the lab, on
synthetic traffic. Read the warnings in the report header.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

import numpy as np

from . import SYNTHETIC_WARNING, WEAK_LABEL_WARNING, data, export, synthetic
from .features import FEATURE_NAMES

THRESHOLD = 60  # rule band edge "likely_automation"
BANDS = ("human", "unsure", "likely_automation", "confirmed")

#: Binary flags worth naming in a disagreement signature.
_SIGNATURE_FLAGS = (
    "id_spoofed",
    "id_family_verified",
    "id_family_unverified",
    "id_search_verified",
    "id_search_unverified",
    "ua_raw_tool",
    "ip_datacenter",
    "hdr_no_accept_language",
    "hdr_no_accept",
    "bh_honeypot",
    "bh_honeypot_offender",
    "bh_no_assets",
    "bh_metronomic",
    "ja4_ua_rotation",
    "ja4_raw_tool_shape",
    "challenge_passed",
)


def band(s: np.ndarray) -> np.ndarray:
    return np.digitize(s, [20, 60, 85])


def confusion(y: np.ndarray, pred: np.ndarray, w: np.ndarray) -> dict:
    """Weighted confusion matrix + rates. y, pred in {0,1}."""
    out = {}
    for name, t, p in (("tp", 1, 1), ("fp", 0, 1), ("tn", 0, 0), ("fn", 1, 0)):
        m = (y == t) & (pred == p)
        out[name] = {"rows": int(m.sum()), "weighted": float(w[m].sum())}
    tp, fp = out["tp"]["weighted"], out["fp"]["weighted"]
    tn, fn = out["tn"]["weighted"], out["fn"]["weighted"]
    out["precision"] = tp / (tp + fp) if tp + fp else None
    out["recall"] = tp / (tp + fn) if tp + fn else None
    out["false_positive_rate"] = fp / (fp + tn) if fp + tn else None
    out["accuracy"] = (tp + tn) / (tp + tn + fp + fn) if tp + tn + fp + fn else None
    return out


def _auc(y: np.ndarray, s: np.ndarray, w: np.ndarray) -> float | None:
    if len(set(y.tolist())) < 2:
        return None
    from sklearn.metrics import roc_auc_score

    return float(roc_auc_score(y, s, sample_weight=w))


def signature(x: np.ndarray) -> str:
    on = [n for n in _SIGNATURE_FLAGS if x[FEATURE_NAMES.index(n)] == 1]
    return "+".join(on) if on else "(no flags)"


def build_report(
    ds: data.Dataset,
    shadow: np.ndarray,
    *,
    weak_negatives: bool = True,
    ignore: frozenset[str] = frozenset(),
    top: int = 12,
    synthetic_data: bool = False,
) -> dict:
    """The full report as a dict. shadow: 0-100 per row, NaN = none."""
    has = ~np.isnan(shadow)
    y, src = ds.labels(weak_negatives=weak_negatives, ignore=ignore)
    rep: dict = {
        "warnings": [WEAK_LABEL_WARNING] + ([SYNTHETIC_WARNING] if synthetic_data else []),
        "rows": len(ds),
        "rows_with_shadow": int(has.sum()),
        "weighted_rows": float(ds.weight.sum()),
        "source": ds.source,
        "time_range": [str(ds.ts.min()), str(ds.ts.max())] if len(ds) else None,
        "label_sources": dict(Counter(src)),
        "negatives_ignore": sorted(ignore),
    }
    if not has.any():
        rep["note"] = "no shadow scores: load a model (MODEL_FILE) or pass --model"
        return rep
    d = ds.subset(has)
    s = shadow[has]
    yl = y[has]
    srcl = [src[i] for i in np.flatnonzero(has)]
    r = d.rule_score.astype(float)
    rule_pos, model_pos = (r >= THRESHOLD).astype(int), (s >= THRESHOLD).astype(int)
    w = d.weight

    agree = rule_pos == model_pos
    bm = np.zeros((4, 4))
    np.add.at(bm, (band(r), band(s)), w)
    rep["agreement"] = {
        "threshold": THRESHOLD,
        "rows_agree": float(agree.mean()),
        "weighted_agree": float(w[agree].sum() / w.sum()),
        "rule_pos_model_neg": int(((rule_pos == 1) & (model_pos == 0)).sum()),
        "rule_neg_model_pos": int(((rule_pos == 0) & (model_pos == 1)).sum()),
        "band_matrix_weighted": {
            "rows=rule,cols=model": list(BANDS),
            "matrix": bm.round(2).tolist(),
        },
        "mean_abs_score_diff": float(np.abs(r - s).mean()),
    }

    lab = yl >= 0
    rep["vs_labels"] = {
        "labelled_rows": int(lab.sum()),
        "rules": confusion(yl[lab], rule_pos[lab], w[lab]),
        "model": confusion(yl[lab], model_pos[lab], w[lab]),
        "auc_rules": _auc(yl[lab], r[lab], w[lab]),
        "auc_model": _auc(yl[lab], s[lab], w[lab]),
    }
    per_src: dict[str, dict] = {}
    for name in sorted(set(srcl)):
        m = np.array([x == name for x in srcl])
        per_src[name] = {
            "rows": int(m.sum()),
            "mean_rule": float(r[m].mean()),
            "mean_shadow": float(s[m].mean()),
            "rule_pos": float(rule_pos[m].mean()),
            "model_pos": float(model_pos[m].mean()),
        }
    rep["by_label_source"] = per_src

    groups: dict[tuple, list[int]] = defaultdict(list)
    for i in np.flatnonzero(~agree):
        who = d.profile[i] if d.profile else d.family[i]
        groups[(who, signature(d.X[i]), "rule+" if rule_pos[i] else "model+")].append(i)
    rows = sorted(groups.items(), key=lambda kv: -w[kv[1]].sum())[:top]
    rep["disagreements"] = [
        {
            "who": k[0],
            "signature": k[1],
            "direction": k[2],
            "rows": len(ix),
            "weighted": float(w[ix].sum()),
            "mean_rule": float(r[ix].mean()),
            "mean_shadow": float(s[ix].mean()),
            "label": srcl[ix[0]],
        }
        for k, ix in rows
    ]

    if d.profile:
        gt: dict[str, dict] = {}
        for name in sorted(set(d.profile)):
            m = np.array([p == name for p in d.profile])
            gt[name] = {
                "rows": int(m.sum()),
                "automated": name in synthetic.AUTOMATED_PROFILES,
                "mean_rule": float(r[m].mean()),
                "mean_shadow": float(s[m].mean()),
                "rule_pos": float(rule_pos[m].mean()),
                "model_pos": float(model_pos[m].mean()),
            }
        rep["simulator_ground_truth"] = gt
    return rep


def _pct(v: float | None) -> str:
    return "n/a" if v is None else f"{100 * v:.1f}%"


def to_markdown(rep: dict) -> str:
    out = ["# Fencepost shadow-model evaluation", ""]
    for wmsg in rep["warnings"]:
        out += [f"> **WARNING** {wmsg}", ""]
    out += [
        f"rows: {rep['rows']} (with shadow score: {rep['rows_with_shadow']}, weighted "
        f"{rep['weighted_rows']:.0f}) · source: {rep['source']} · range: {rep['time_range']}",
        "",
    ]
    out += [
        "label sources: " + ", ".join(f"{k}={v}" for k, v in sorted(rep["label_sources"].items())),
        "",
    ]
    if "agreement" not in rep:
        out.append(rep.get("note", ""))
        return "\n".join(out)
    a = rep["agreement"]
    out += [
        "## Rules vs model (threshold 60)",
        "",
        f"agreement: {_pct(a['rows_agree'])} of rows, {_pct(a['weighted_agree'])} weighted; "
        f"rule+/model-: {a['rule_pos_model_neg']}, rule-/model+: {a['rule_neg_model_pos']}; "
        f"mean |rule - shadow|: {a['mean_abs_score_diff']:.1f}",
        "",
        "| rule \\ model | " + " | ".join(BANDS) + " |",
        "|---" * 5 + "|",
    ]
    for b, row in zip(BANDS, a["band_matrix_weighted"]["matrix"], strict=True):
        out.append(f"| {b} | " + " | ".join(f"{v:.0f}" for v in row) + " |")
    v = rep["vs_labels"]
    out += [
        "",
        f"## Against weak labels ({v['labelled_rows']} labelled rows)",
        "",
        "| | TP | FP | TN | FN | precision | recall | FPR | AUC |",
        "|---" * 9 + "|",
    ]
    for who in ("rules", "model"):
        c = v[who]
        auc = v["auc_" + who]
        out.append(
            f"| {who} | {c['tp']['rows']} | {c['fp']['rows']} | {c['tn']['rows']} | "
            f"{c['fn']['rows']} | {_pct(c['precision'])} | {_pct(c['recall'])} | "
            f"{_pct(c['false_positive_rate'])} | {'n/a' if auc is None else f'{auc:.3f}'} |"
        )
    out += [
        "",
        "| label source | rows | mean rule | mean shadow | rule ≥60 | model ≥60 |",
        "|---" * 6 + "|",
    ]
    for k, s in rep["by_label_source"].items():
        out.append(
            f"| {k} | {s['rows']} | {s['mean_rule']:.1f} | {s['mean_shadow']:.1f} | "
            f"{_pct(s['rule_pos'])} | {_pct(s['model_pos'])} |"
        )
    if rep.get("simulator_ground_truth"):
        out += [
            "",
            "## Simulator ground truth (synthetic profiles only — not real traffic)",
            "",
            "| profile | automated | rows | mean rule | mean shadow | rule ≥60 | model ≥60 |",
            "|---" * 7 + "|",
        ]
        for k, s in rep["simulator_ground_truth"].items():
            out.append(
                f"| {k} | {s['automated']} | {s['rows']} | {s['mean_rule']:.1f} | "
                f"{s['mean_shadow']:.1f} | {_pct(s['rule_pos'])} | {_pct(s['model_pos'])} |"
            )
    out += [
        "",
        "## Where rules and model disagree",
        "",
        "| who | signature | direction | rows | mean rule | mean shadow | label |",
        "|---" * 7 + "|",
    ]
    for g in rep["disagreements"]:
        out.append(
            f"| {g['who']} | {g['signature']} | {g['direction']} | {g['rows']} | "
            f"{g['mean_rule']:.1f} | {g['mean_shadow']:.1f} | {g['label']} |"
        )
    if not rep["disagreements"]:
        out.append("| (none) | | | | | | |")
    if "parity" in rep:
        p = rep["parity"]
        out += [
            "",
            f"Go/Python parity on logged rows: {p['compared']} compared, "
            f"{p['mismatched']} mismatched (model {p['model_id']}).",
        ]
    return "\n".join(out) + "\n"


def ignore_set(args: argparse.Namespace) -> frozenset[str]:
    return frozenset(x.strip() for x in args.negatives_ignore.split(",") if x.strip())


def load_dataset(args: argparse.Namespace) -> data.Dataset:
    if args.synthetic:
        return data.from_rows(synthetic.generate(args.n, seed=args.seed), source="synthetic")
    if not args.clickhouse_url:
        raise SystemExit("need --clickhouse-url (with --from/--to) or --synthetic")
    end = args.to or (datetime.utcnow() + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
    start = args.from_ or "1970-01-01 00:00:00"
    rows = data.fetch_clickhouse(
        args.clickhouse_url, start.replace("T", " "), end.replace("T", " "), site=args.site
    )
    host = args.clickhouse_url.split("@")[-1]
    return data.from_rows(rows, source=f"clickhouse:{host}")


def add_data_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--clickhouse-url", default="", help="http://user:pass@host:8123")
    p.add_argument(
        "--from", dest="from_", default="", help="start (inclusive), ISO or 'YYYY-MM-DD HH:MM:SS'"
    )
    p.add_argument("--to", default="", help="end (exclusive); default now")
    p.add_argument("--site", default="", help="only this site_id")
    p.add_argument(
        "--synthetic",
        action="store_true",
        help="generate rows from the simulator profiles instead (pipeline testing only)",
    )
    p.add_argument(
        "--lab",
        action="store_true",
        help="the ClickHouse data comes from the sim lab (marks everything synthetic)",
    )
    p.add_argument("--n", type=int, default=20000, help="synthetic rows")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument(
        "--negatives-ignore",
        default="",
        help="comma list of soft flags (bh_no_assets, bh_metronomic) that do not disqualify a "
        "negative; lab workaround, recorded in the model meta and report (see labels.py)",
    )
    p.add_argument(
        "--no-weak-negatives",
        action="store_true",
        help="only challenge_human negatives (see labels.py)",
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="fencepost-eval",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_data_args(p)
    p.add_argument("--model", default="", help="model.json: compute shadow scores offline")
    p.add_argument("--json", default="", help="also write the report as JSON here")
    args = p.parse_args(argv)

    ds = load_dataset(args)
    shadow = ds.shadow_score.copy()
    parity = None
    if args.model:
        model = export.load(args.model)
        offline = export.predict_score(model, ds.X).astype(float)
        mid = model.get("meta", {}).get("model_id", "")
        logged = ~np.isnan(shadow) & np.array([m == mid for m in ds.model_id], dtype=bool)
        if logged.any():
            parity = {
                "compared": int(logged.sum()),
                "mismatched": int((offline[logged] != shadow[logged]).sum()),
                "model_id": mid,
            }
        shadow = offline
    rep = build_report(
        ds,
        shadow,
        weak_negatives=not args.no_weak_negatives,
        ignore=ignore_set(args),
        synthetic_data=args.synthetic or args.lab,
    )
    if parity:
        rep["parity"] = parity
    sys.stdout.write(to_markdown(rep))
    if args.json:
        with open(args.json, "w") as f:
            json.dump(rep, f, indent=2, default=str)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
