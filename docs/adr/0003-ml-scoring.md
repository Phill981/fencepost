# ADR 0003 · ML scoring: feature logging and a shadow-only tree model

**Status:** accepted for shadow mode · 2026-10-15. Letting a model influence a verdict
needs a new ADR (see "Gates" below).

## Context

The build plan says: "Rules first, model later. Phase 1 ships hand-tuned weights with a
feature-flagged logging path that records every feature vector plus the final verdict.
After roughly 50M labelled events a gradient-boosted tree replaces the weights; the API
contract does not change."

There is no real traffic yet. What can be built now is the **pipeline**: a versioned
feature vector, logging, labels, training, export, an evaluator on the hot path, and a
way to compare model and rules offline. The model itself cannot be meaningful yet. The
only traffic available is the sim lab's, whose "bots" are hand-written profiles in
`sim/simulator/main.py`. A model trained on that data learns those profiles back. It is a
pipeline test, not a detector.

## Decision

### 1. Feature vector v1 (`services/decide/internal/model/features.go`)

31 numeric features derived from the evidence the rule layers already produce, plus the
final rule score. Every value is a small integer, so float32 storage, float32 thresholds
and float64 evaluation all compare exactly. No raw IP, UA, path or JA4 string is ever
part of the vector. Tri-state features are `-1` when the layer did not run (decide skips
costly layers once cheap ones decide), `0` when it ran without a hit, and `1` on a hit.

| # | name | source |
|---|---|---|
| 0 | rule_score | final score 0-100 (after challenge adjustment) |
| 1-6 | id_none, id_search_verified, id_search_unverified, id_family_verified, id_family_unverified, id_spoofed | layer 1 table match kind (one-hot) |
| 7 | verified | result identity verified (ranges or WBA) |
| 8 | wba_status | 0 none, 1 verified, 2 invalid, 3 pending, 4 untrusted origin, 5 keys unavailable |
| 9 | layer2_ran | layer 2 ran (no declared identity) |
| 10-11 | ua_raw_tool, ip_datacenter | tri, layer 2 |
| 12-14 | hdr_no_accept, hdr_no_accept_language, hdr_no_referer | header names, every request |
| 15 | hdr_count | number of forwarded headers, capped at 64 |
| 16-17 | rate_pm, rate_bucket | layer 3 (per-IP req/min capped at 10000; bucket 0/1/2) |
| 18 | late_ran | layers 4-5 ran (`Result.Inconclusive()`) |
| 19-22 | bh_honeypot, bh_honeypot_offender, bh_no_assets, bh_metronomic | tri, behaviour |
| 23-25 | ja4_present, ja4_ua_rotation, ja4_raw_tool_shape | JA4 (tri when late_ran and JA4 sent) |
| 26-27 | rep_ip_band, rep_ja4_band | reputation band, -1 not looked up / 0 / 1 medium / 2 high |
| 28-30 | challenge_enabled, challenge_token_present, challenge_passed | layer 4c |

Versioning: `FeatureVersion` plus an FNV-64a `SchemaHash` over the ordered names, pinned
in Go and Python tests (`0xe5a6fd50785bcf13`). Any change to the vector bumps the
version. A model file names its version and the exact names it was trained on, and decide
rejects a mismatch. Rows carry `feature_version` too.

Not in v1, on purpose: the HTTP/2 fingerprint layer (`internal/h2fp`) was still being
built when v1 was frozen. Its evidence strings (`h2:*`) are already stored in each row's
`evidence` column, so v2 can add them without losing history. The behaviour layer's raw
ratios and timing (asset ratio, gap CV) are not exposed by `internal/behaviour`, so only
its boolean verdicts are features.

### 2. Logging (`FEATURE_LOGGING`, `FEATURE_LOG_RATE`, `infra/clickhouse/006_features.sql`)

- `FEATURE_LOGGING=0` by default. When it is off and no `MODEL_FILE` is set, `api.Server.Shadow`
  is nil and the hook costs one nil check.
- When it is on, each decision is sampled with probability `FEATURE_LOG_RATE` (default
  0.01). A sampled row goes to the `features` table with ts, site, request id, the
  vector, rule score/band, verdict, mode, family, group, evidence, shadow score, model id
  and `sample_rate` = 1/p (the same weighting convention as `events` and `crawl_ledger`).
  Allowlisted requests are not logged, because they are never scored.
- The sink is its own type (`internal/model/sink.go`, not `internal/events`). It follows
  the same contract: a bounded queue, `Push` never blocks, overflow is counted and dropped,
  batches of 500 or 1 s go out as async ClickHouse inserts, and without a URL rows stay in
  a memory ring.

### 3. Labels (`services/trainer/src/fencepost_trainer/labels.py`)

Weak labels come from high-confidence rule outcomes, in one pure, tested function:

- **automated (1)**, in precedence order: `impersonator` (spoofed identity), `honeypot`
  (hit or repeat offender), `raw_tool`, `verified_crawler` (verified by ranges or WBA;
  this means "automated", not "bad").
- **human (0)**: `challenge_human` (solved the challenge and layers 4-5 ran clean);
  `browser_like` (weak tier, on by default, `--no-weak-negatives` turns it off): no
  identity, clean layers 4-5, full browser headers, not a datacenter IP, not a raw tool,
  low rate.
- Everything else is unlabelled and excluded from training.

Known biases:
- **Circularity.** Labels are functions of the features, and the rule score already
  counts the same evidence. A model trained on them re-learns the rules, so agreement
  with the labels proves that the plumbing works, not that the model detects anything.
  `--drop-label-features` trains without the label-defining columns to measure this,
  but `rule_score` still leaks most of the information.
- **Selection bias.** The traffic where a model would help (the unsure band, UA rotators,
  residential-proxy scrapers) is exactly what stays unlabelled.
- **Positive mix.** Verified crawlers and impersonators dominate the positives, so
  "automated" leans towards "looks like a declared bot".
- `browser_like` is the rules' own human band. A scraper with browser headers on a
  residential IP is labelled human. `challenge_human` is better, but it only exists
  on sites that turned the challenge on.
- A detector that is not configured reads as "ran, no hit", which inflates `browser_like`.
- The two scales differ. A verified search engine has rule score 10 (the rules score
  "should be acted on", and policy allows search engines), but it is labelled
  automated. Comparing the two at the 60 edge is therefore apples to oranges for that
  group. The disagreement table shows it, and that is expected.

Lab finding: the simulator's humans never fetch js, css or images, so after about 10
requests every simulated visitor trips `behaviour:no_assets`. Under the labelling
function above, the lab therefore has **no negatives at all**. The trainer will not
silently relax this. `--negatives-ignore bh_no_assets` waives that one soft flag for the
negative tiers only. It is recorded in the model's `meta.negatives_ignore` and in every
report, and it should only ever be used on lab data. It widens `browser_like` to exactly
the asset-starved clients the flag exists to catch. The proper fix is in the simulator
(fetch assets for human profiles), which is outside this change.

Train/test split is **by time**: the last `--holdout-frac` (default 20 %) of the window
is held out. It is never a random split.

### 4. Model and file format

The trainer fits scikit-learn's `HistGradientBoostingClassifier` (defaults: 100
iterations, depth ≤ 6, ≤ 31 leaves, weights = `sample_rate`) and exports
`fencepost-tree-ensemble` v1 JSON:

```json
{"format": "fencepost-tree-ensemble", "format_version": 1,
 "feature_version": 1, "feature_names": ["rule_score", "..."],
 "base_score": -0.42,
 "trees": [{"feature": [0,-1,-1], "threshold": [59.5,0,0],
            "left": [1,-1,-1], "right": [2,-1,-1], "value": [0,-1.3,2.1]}],
 "meta": {"model_id": "...", "synthetic": true, "warning": "...", "shadow_only": true}}
```

A node goes left when `x[feature] <= threshold`. Leaves have `left = right = -1`.
`score = round(100 · sigmoid(base_score + Σ leaf))`, clamped to 0-100. The trainer checks
that the export reproduces `predict_proba` to 1e-9 before it writes the file.

The Go evaluator (`internal/model/ensemble.go`) is dependency-free. It validates the
whole file at load and uses all of it or none of it. It checks format and version,
exact feature names, at most 500 trees, depth at most 16, at most 2^17-1 nodes per tree,
feature indices in range, children after their parent, exactly one parent per non-root
node (so no cycles, shared nodes or unreachable nodes), finite numbers, thresholds exact
in float32, no unknown fields and no trailing data. Nodes are 16 bytes (float32
threshold, int32 feature/left/right) and leaf values sit in a separate float64 array.
A file that fails validation is logged at boot and decide runs without shadow scoring.

### 5. Shadow mode

`model.Shadow.Observe` runs after the response is final. It takes its input by value,
returns nothing and recovers its own panics (decide's fail-open recover would otherwise
turn a shadow bug into a changed verdict). The shadow score is only ever written to the
`features` row, next to the rule score. It is not added to `DecideResponse`, the events
or the ledger. `TestShadowNeverAltersVerdict` asserts that decide responses are
byte-identical with no shadow, with logging only, and with models that always score 100
or always score 0.

Offline, `fencepost-eval` reports rules-vs-model agreement (at 60 and as a band matrix),
confusion matrices of both against the weak labels, per-label-source and (on synthetic
data) per-simulator-profile scores, the largest groups where model and rules disagree,
and a Go/Python parity check on logged rows.

## Gates before any model may influence a verdict

None of these is met today:

1. **Real labelled data at the planned scale** (about 50M labelled events across many
   sites and weeks), from production traffic, not the lab.
2. **Labels that are not the rules.** At least one label source independent of the
   feature vector, such as customer-confirmed abuse or false-positive reports, a
   reviewed sample of the unsure band, challenge outcomes on enforced routes, or a
   chargeback/payment signal for pay-per-crawl. A model that only agrees with the rules
   adds nothing.
3. **Calibration and stability.** The model is calibrated on a time-held-out window,
   and its metrics hold across several consecutive windows and across sites. Drift
   monitoring is in place (per-feature distribution and score distribution against the
   training window).
4. **Shadow results reviewed.** Weeks of shadow scores on production traffic, where every
   large disagreement group has been looked at by a person, and the false-positive rate
   on human-labelled traffic is at or below the rules'.
5. **Data residency.** Feature rows currently go to `CLICKHOUSE_URL` (the default region)
   for every site. Before production logging they must follow the site's region, as
   events and the ledger do. Training must also run per region, or only on data that
   may be moved.
6. **Contract and rollout.** The API contract is unchanged (the score stays 0-100 and the
   verdict comes from policy). The rollout runs behind a per-site flag, starting in
   monitor mode, keeps the rule score as a floor/ceiling guard (for example, a verified
   identity is never overridden), and has a one-flag rollback.
7. **A new ADR** that records the evaluation and supersedes this one's "shadow only".

## Consequences

- The default deployment pays nothing (a nil check). With a model loaded, an evaluation
  costs well under the decide budget (see `services/decide/README.md` for the numbers),
  and a logged row costs one queue push.
- The vector is now a contract. Changing a layer's evidence strings changes the features,
  so such a change must bump `FeatureVersion`. The pinned-hash tests force that.
- Lab models and synthetic models are tagged `meta.synthetic = true` and carry a warning
  in the file, in the boot log line and in every report.
