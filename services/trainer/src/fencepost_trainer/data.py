"""Rows of the ClickHouse `features` table (infra/clickhouse/006_features.sql)
as numpy arrays, plus the ClickHouse loader and the time-based split."""

from __future__ import annotations

import base64
import json
import urllib.parse
import urllib.request
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from .features import FEATURE_VERSION, NUM_FEATURES
from .labels import label_vector

TS_FORMAT = "%Y-%m-%d %H:%M:%S.%f"


@dataclass
class Dataset:
    X: np.ndarray  # (n, NUM_FEATURES) float64
    ts: np.ndarray  # (n,) datetime64[ms]
    rule_score: np.ndarray  # (n,) int
    shadow_score: np.ndarray  # (n,) float, NaN = no shadow score
    weight: np.ndarray  # (n,) float, = sample_rate column (1 / sampling probability)
    family: list[str]
    evidence: list[tuple[str, ...]]
    site: list[str]
    #: Simulator ground truth (synthetic data only; empty otherwise).
    profile: list[str] = field(default_factory=list)
    model_id: list[str] = field(default_factory=list)
    source: str = ""

    def __len__(self) -> int:
        return len(self.rule_score)

    def labels(
        self, *, weak_negatives: bool = True, ignore: frozenset[str] = frozenset()
    ) -> tuple[np.ndarray, list[str]]:
        """(y with -1 for unlabelled, label source per row)."""
        y = np.full(len(self), -1, dtype=np.int8)
        src: list[str] = []
        for i, x in enumerate(self.X):
            lab = label_vector(x, weak_negatives=weak_negatives, ignore=ignore)
            if lab.y is not None:
                y[i] = lab.y
            src.append(lab.source)
        return y, src

    def subset(self, mask: np.ndarray) -> Dataset:
        idx = np.flatnonzero(mask)
        return Dataset(
            X=self.X[idx],
            ts=self.ts[idx],
            rule_score=self.rule_score[idx],
            shadow_score=self.shadow_score[idx],
            weight=self.weight[idx],
            family=[self.family[i] for i in idx],
            evidence=[self.evidence[i] for i in idx],
            site=[self.site[i] for i in idx],
            profile=[self.profile[i] for i in idx] if self.profile else [],
            model_id=[self.model_id[i] for i in idx],
            source=self.source,
        )


def _parse_ts(v: str | datetime) -> datetime:
    if isinstance(v, datetime):
        return v
    s = v.replace("T", " ").rstrip("Z")
    if "." not in s:
        s += ".000"
    return datetime.strptime(s, TS_FORMAT)


def from_rows(rows: Iterable[Mapping], *, source: str = "") -> Dataset:
    """Build a Dataset from features-table rows (dicts with the column names).
    Rows of another feature_version are skipped: their layout differs."""
    X, ts, rs, ss, w, fam, ev, site, prof, mid = [], [], [], [], [], [], [], [], [], []
    for r in rows:
        if int(r.get("feature_version", FEATURE_VERSION)) != FEATURE_VERSION:
            continue
        f = r["features"]
        if len(f) != NUM_FEATURES:
            raise ValueError(f"row has {len(f)} features, v{FEATURE_VERSION} has {NUM_FEATURES}")
        X.append([float(v) for v in f])
        ts.append(np.datetime64(_parse_ts(r["ts"]), "ms"))
        rs.append(int(r["rule_score"]))
        s = r.get("shadow_score")
        ss.append(np.nan if s is None else float(s))
        w.append(float(r.get("sample_rate", 1) or 1))
        fam.append(str(r.get("family", "")))
        ev.append(tuple(r.get("evidence", ()) or ()))
        site.append(str(r.get("site_id", "")))
        mid.append(str(r.get("model_id", "") or ""))
        if "profile" in r:
            prof.append(str(r["profile"]))
    return Dataset(
        X=np.asarray(X, dtype=np.float64).reshape(-1, NUM_FEATURES),
        ts=np.asarray(ts, dtype="datetime64[ms]"),
        rule_score=np.asarray(rs, dtype=np.int64),
        shadow_score=np.asarray(ss, dtype=np.float64),
        weight=np.asarray(w, dtype=np.float64),
        family=fam,
        evidence=ev,
        site=site,
        profile=prof,
        model_id=mid,
        source=source,
    )


def time_split(ds: Dataset, holdout_frac: float = 0.2) -> tuple[Dataset, Dataset, datetime]:
    """Hold out the LAST holdout_frac of the time range (never a random split:
    traffic drifts, and a random split leaks a session's neighbours into the
    test set). Returns (train, test, cutoff)."""
    if len(ds) == 0:
        raise ValueError("empty dataset")
    order = np.sort(ds.ts)
    k = min(len(order) - 1, max(0, int(len(order) * (1 - holdout_frac))))
    cutoff = order[k]
    train = ds.subset(ds.ts < cutoff)
    test = ds.subset(ds.ts >= cutoff)
    return train, test, cutoff.astype(datetime)


COLUMNS = (
    "ts, site_id, request_id, feature_version, features, rule_score, rule_band, verdict, mode, "
    "family, family_group, evidence, shadow_score, model_id, sample_rate"
)


def fetch_clickhouse(
    url: str,
    start: str,
    end: str,
    *,
    site: str = "",
    limit: int = 5_000_000,
    timeout: float = 120.0,
) -> list[dict]:
    """Rows with start <= ts < end from the features table, over ClickHouse's
    HTTP interface. Credentials come from the URL userinfo. Values are passed
    as query parameters, never interpolated."""
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname or "localhost"
    netloc = host + (f":{parts.port}" if parts.port else "")
    base = urllib.parse.urlunsplit((parts.scheme or "http", netloc, parts.path or "/", "", ""))
    where = (
        "ts >= {from:DateTime64(3)} AND ts < {to:DateTime64(3)} AND feature_version = {fv:UInt16}"
    )
    if site:
        where += " AND site_id = {site:String}"
    query = (
        f"SELECT {COLUMNS} FROM features WHERE {where} ORDER BY ts "
        f"LIMIT {int(limit)} FORMAT JSONEachRow"
    )
    params = {
        "param_from": start,
        "param_to": end,
        "param_fv": str(FEATURE_VERSION),
        "param_site": site,
    }
    req = urllib.request.Request(
        base + "?" + urllib.parse.urlencode(params), data=query.encode(), method="POST"
    )
    if parts.username:
        token = (
            f"{urllib.parse.unquote(parts.username)}:{urllib.parse.unquote(parts.password or '')}"
        )
        req.add_header("Authorization", "Basic " + base64.b64encode(token.encode()).decode())
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (operator-supplied URL)
        return [json.loads(line) for line in resp.read().decode().splitlines() if line.strip()]
