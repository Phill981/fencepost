import json
import subprocess

import numpy as np
import pytest

from fencepost_trainer import data, export, synthetic, train


@pytest.fixture(scope="module")
def trained(tmp_path_factory):
    ds = data.from_rows(synthetic.generate(6000, seed=3), source="synthetic")
    clf, cols = train.fit(ds, max_iter=40, max_depth=6)
    model = export.export_hgb(clf, columns=cols, meta={"model_id": "pytest", "synthetic": True})
    path = tmp_path_factory.mktemp("m") / "model.json"
    export.save(model, path)
    return ds, clf, cols, model, path


def test_export_matches_sklearn(trained):
    ds, clf, cols, model, _ = trained
    sk = clf.predict_proba(ds.X[:, cols])[:, 1]
    ours = 1 / (1 + np.exp(-export.predict_raw(model, ds.X)))
    np.testing.assert_allclose(ours, sk, atol=1e-10)


def test_export_format_round_trip(trained):
    _, _, _, model, path = trained
    loaded = export.load(path)
    assert loaded == json.loads(json.dumps(model))
    assert loaded["format"] == "fencepost-tree-ensemble" and loaded["format_version"] == 1
    assert 1 <= len(loaded["trees"]) <= export.MAX_TREES
    for t in loaded["trees"]:
        n = len(t["feature"])
        assert all(len(t[k]) == n for k in ("threshold", "left", "right", "value"))
        for i, (lft, rgt) in enumerate(zip(t["left"], t["right"], strict=True)):
            assert (lft == -1) == (rgt == -1)
            if lft >= 0:
                assert i < lft < n and i < rgt < n
                assert float(np.float32(t["threshold"][i])) == t["threshold"][i]
        assert export.tree_depth(t) <= export.MAX_DEPTH


def test_drop_label_features_never_splits_on_them():
    ds = data.from_rows(synthetic.generate(3000, seed=4))
    clf, cols = train.fit(ds, drop_label_features=True, max_iter=20)
    model = export.export_hgb(clf, columns=cols)
    used = {
        f
        for t in model["trees"]
        for f, lft in zip(t["feature"], t["left"], strict=True)
        if lft >= 0
    }
    assert used <= set(cols)
    np.testing.assert_allclose(
        1 / (1 + np.exp(-export.predict_raw(model, ds.X))),
        clf.predict_proba(ds.X[:, cols])[:, 1],
        atol=1e-10,
    )


def test_go_evaluator_accepts_and_matches(trained, model_check, tmp_path):
    ds, _, _, model, path = trained
    ok = subprocess.run([str(model_check), str(path)], capture_output=True, text=True)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert json.loads(ok.stdout)["ok"] is True

    X = ds.X[:1500]
    vecs = "\n".join(json.dumps(x.tolist()) for x in X) + "\n"
    res = subprocess.run(
        [str(model_check), "-eval", str(path)],
        input=vecs,
        capture_output=True,
        text=True,
        check=True,
    )
    go = [json.loads(line) for line in res.stdout.splitlines()]
    assert len(go) == len(X)
    np.testing.assert_allclose([g["raw"] for g in go], export.predict_raw(model, X), atol=1e-9)
    assert [g["score"] for g in go] == export.predict_score(model, X).tolist()


def test_go_evaluator_rejects_broken_file(trained, model_check, tmp_path):
    _, _, _, model, _ = trained
    bad = json.loads(json.dumps(model))
    bad["trees"][0]["left"][0] = 0  # cycle
    p = tmp_path / "bad.json"
    export.save(bad, p)
    res = subprocess.run([str(model_check), str(p)], capture_output=True, text=True)
    assert res.returncode == 1 and json.loads(res.stdout)["ok"] is False
    bad = json.loads(json.dumps(model))
    bad["feature_names"][0] = "renamed"
    export.save(bad, p)
    assert subprocess.run([str(model_check), str(p)], capture_output=True).returncode == 1


def test_export_rejects_non_binary():
    from sklearn.ensemble import HistGradientBoostingClassifier

    clf = HistGradientBoostingClassifier(max_iter=2).fit(
        np.zeros((6, 31)) + np.arange(6)[:, None], [0, 1, 2, 0, 1, 2]
    )
    with pytest.raises(ValueError):
        export.export_hgb(clf)
