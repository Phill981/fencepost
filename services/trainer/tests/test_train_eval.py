import json

import numpy as np

from fencepost_trainer import SYNTHETIC_WARNING, data, evaluate, export, synthetic, train


def test_time_split_holds_out_the_end():
    ds = data.from_rows(synthetic.generate(1000, seed=1))
    tr, te, cutoff = data.time_split(ds, 0.25)
    assert len(tr) + len(te) == len(ds)
    assert tr.ts.max() < te.ts.min()
    assert abs(len(te) - 250) <= 2


def test_rows_of_other_versions_are_skipped():
    rows = synthetic.generate(10)
    rows[0] = dict(rows[0], feature_version=2, features=[0.0] * 40)
    assert len(data.from_rows(rows)) == 9


def test_cli_train_synthetic_writes_valid_model(tmp_path, capsys):
    out, rep = tmp_path / "model.json", tmp_path / "report.json"
    assert (
        train.main(
            [
                "--synthetic",
                "--n",
                "5000",
                "--out",
                str(out),
                "--report",
                str(rep),
                "--max-iter",
                "30",
            ]
        )
        == 0
    )
    m = export.load(out)
    assert m["meta"]["synthetic"] is True and m["meta"]["shadow_only"] is True
    assert m["meta"]["model_id"].startswith("fp-syn-")
    assert "SYNTHETIC" in m["meta"]["warning"]
    r = json.loads(rep.read_text())
    assert SYNTHETIC_WARNING in r["warnings"]
    assert r["vs_labels"]["labelled_rows"] > 0
    printed = capsys.readouterr().out
    assert "WARNING" in printed and "Simulator ground truth" in printed


def test_cli_eval_report(tmp_path, capsys):
    out = tmp_path / "model.json"
    train.main(["--synthetic", "--n", "4000", "--out", str(out), "--max-iter", "20"])
    capsys.readouterr()
    js = tmp_path / "eval.json"
    assert (
        evaluate.main(
            ["--synthetic", "--n", "3000", "--seed", "9", "--model", str(out), "--json", str(js)]
        )
        == 0
    )
    md = capsys.readouterr().out
    for section in ("Rules vs model", "Against weak labels", "Where rules and model disagree"):
        assert section in md
    r = json.loads(js.read_text())
    a = r["agreement"]
    assert 0 <= a["rows_agree"] <= 1
    assert np.isclose(sum(map(sum, a["band_matrix_weighted"]["matrix"])), r["weighted_rows"])
    c = r["vs_labels"]["model"]
    assert (
        c["tp"]["rows"] + c["fp"]["rows"] + c["tn"]["rows"] + c["fn"]["rows"]
        == r["vs_labels"]["labelled_rows"]
    )


def test_report_counts_disagreements_and_parity():
    rows = synthetic.generate(400, seed=2)
    for i, r in enumerate(rows):
        r["shadow_score"] = 100 - r["rule_score"] if i % 2 else r["rule_score"]
        r["model_id"] = "m1"
    ds = data.from_rows(rows)
    rep = evaluate.build_report(ds, ds.shadow_score)
    a = rep["agreement"]
    assert a["rule_pos_model_neg"] + a["rule_neg_model_pos"] > 0
    assert rep["disagreements"]
    assert sum(g["rows"] for g in rep["disagreements"]) <= len(ds)


def test_report_without_shadow_scores():
    ds = data.from_rows(synthetic.generate(50))
    rep = evaluate.build_report(ds, ds.shadow_score)
    assert "agreement" not in rep and "no shadow scores" in rep["note"]
    assert "WARNING" in evaluate.to_markdown(rep)


def test_confusion_weighted():
    y = np.array([1, 1, 0, 0])
    p = np.array([1, 0, 1, 0])
    c = evaluate.confusion(y, p, np.array([1.0, 2.0, 3.0, 4.0]))
    assert c["tp"]["weighted"] == 1 and c["fn"]["weighted"] == 2
    assert c["precision"] == 0.25 and c["recall"] == 1 / 3
