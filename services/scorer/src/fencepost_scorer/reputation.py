"""Rolling shared-reputation aggregates per ip_prefix / ja4.

Trust model
-----------
Shared reputation is cross-tenant: what one site's traffic does raises the
score of the same IP prefix or JA4 on every other site of the region. So it is
built only from **decide-authored evidence** (services/decide
internal/events/evidence.go): one record per decision decide made, published
with the Kafka header ``fp-kind: evidence``. Rows posted by tenants to
``POST /v1/events`` arrive without that header; the consumer inserts them into
ClickHouse and never shows them to this module, because their score, verdict
and sample_rate are whatever the tenant claims.

An evidence record carries ``site_id`` (the license's site), ``ip_prefix``,
``ja4`` (both as the tenant's SDK reported them for that decision) and decide's
own conclusion: ``bad`` (score before any reputation signal >= 60) and
``hard`` (bad and the verdict was block or limit). Each record weighs 1: decide
sees each decision once, nothing is sampled.

Because a tenant still controls *which* ip_prefix / ja4 its decisions are
about, no single tenant may condemn an identifier:

  * every site's contribution is kept separately and capped at ``SITE_CAP``
    decayed decisions, so a site sending a million bad decisions counts as
    much as one sending ``SITE_CAP``;
  * the published reputation is 0 unless at least ``min_sites`` distinct
    sites (default 3, ``REP_MIN_SITES``) reported bad evidence for it.

Sybil tenants (one operator signing up several sites) remain the residual
risk; docs/security/threat-model.md has the discussion.

Formula
-------
Per identifier and site, three exponentially decayed counters (half-life
~2 h): ``n`` (decisions), ``bad`` and ``hard``. Before counters are read or
added to they are multiplied by ``0.5 ** (dt / half_life)``. Then

  f_s        = min(1, SITE_CAP / n_s)          # per-site cap
  n, bad, hard = sums of f_s * (n_s, bad_s, hard_s)
  bad_sites  = sites with bad_s >= BAD_SITE_MIN
  reputation = 0                                  if bad_sites < min_sites
             = round(100 * w * (0.6 * bad/n + 0.4 * hard/n)), w = n / (n + K)

with K = 20 (volume damping, in decisions). Keys ``fp:rep:ip:<prefix>`` and
``fp:rep:ja4:<ja4>`` are written as integers with a 6 h TTL. Identifiers whose
volume decays below a floor are pruned; the tracker is bounded to
``max_identifiers`` identifiers (lowest volume evicted first) and
``MAX_SITES_PER_ID`` sites each, so a flood of distinct identifiers or sites
costs bounded memory.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

log = logging.getLogger("scorer.reputation")

VOLUME_DAMPING_K = 20.0
BAD_WEIGHT = 0.6
HARD_WEIGHT = 0.4
PRUNE_BELOW = 0.05
#: Decayed decisions one site may contribute per identifier.
SITE_CAP = 50.0
#: Decayed bad decisions that make a site count as reporting an identifier.
BAD_SITE_MIN = 0.5
DEFAULT_MIN_SITES = 3
MAX_SITES_PER_ID = 64
DEFAULT_MAX_IDENTIFIERS = 200_000
#: Accepted identifier shapes (mirrors decide: a /24 or /48 text prefix, a JA4).
MAX_IDENT_LEN = 64


@dataclass
class _Stats:
    n: float = 0.0
    bad: float = 0.0
    hard: float = 0.0
    last: float = 0.0

    def decay_to(self, now: float, half_life: float) -> None:
        dt = now - self.last
        if dt > 0 and self.n > 0:
            f = 0.5 ** (dt / half_life)
            self.n *= f
            self.bad *= f
            self.hard *= f
        self.last = max(self.last, now)


@dataclass
class _Ident:
    sites: dict[str, _Stats] = field(default_factory=dict)

    def volume(self) -> float:
        return sum(st.n for st in self.sites.values())


def score_of(ident: _Ident, min_sites: int = DEFAULT_MIN_SITES) -> int:
    """Map one identifier's per-site counters to a 0-100 reputation (higher = worse)."""
    n = bad = hard = 0.0
    bad_sites = 0
    for st in ident.sites.values():
        if st.n <= 0:
            continue
        f = min(1.0, SITE_CAP / st.n)
        n += st.n * f
        bad += st.bad * f
        hard += st.hard * f
        if st.bad >= BAD_SITE_MIN:
            bad_sites += 1
    if n <= 0 or bad_sites < min_sites:
        return 0
    weight = n / (n + VOLUME_DAMPING_K)
    rep = round(100.0 * weight * (BAD_WEIGHT * bad / n + HARD_WEIGHT * hard / n))
    return max(0, min(100, rep))


def _flag(v) -> bool:
    return v is True or (isinstance(v, int) and not isinstance(v, bool) and v == 1)


def _ident_ok(v) -> bool:
    return isinstance(v, str) and 0 < len(v) <= MAX_IDENT_LEN and v.isascii() and v.isprintable()


def parse_evidence(row: dict) -> dict | None:
    """Validate one decoded evidence record; None when it is unusable."""
    site = row.get("site_id")
    if not isinstance(site, str) or not site or len(site) > 64:
        return None
    ip = row.get("ip_prefix")
    ja4 = row.get("ja4")
    out = {
        "site_id": site,
        "ip_prefix": ip if _ident_ok(ip) else "",
        "ja4": ja4 if _ident_ok(ja4) else "",
        "bad": _flag(row.get("bad")),
        "hard": _flag(row.get("hard")) and _flag(row.get("bad")),
    }
    if not out["ip_prefix"] and not out["ja4"]:
        return None
    return out


class ReputationTracker:
    def __init__(
        self,
        *,
        half_life_s: float = 2 * 3600.0,
        ttl_s: int = 6 * 3600,
        min_sites: int = DEFAULT_MIN_SITES,
        max_identifiers: int = DEFAULT_MAX_IDENTIFIERS,
        clock=time.time,
    ) -> None:
        self.half_life_s = half_life_s
        self.ttl_s = ttl_s
        self.min_sites = max(1, min_sites)
        self.max_identifiers = max(1, max_identifiers)
        self._clock = clock
        self._ids: dict[tuple[str, str], _Ident] = {}
        self.keys_written = 0
        self.publish_failures = 0
        self.evicted = 0

    def __len__(self) -> int:
        return len(self._ids)

    def ingest(self, evidence: list[dict]) -> None:
        """Fold decide-authored evidence records (see parse_evidence) in."""
        now = self._clock()
        for ev in evidence:
            for dim, ident in (("ip", ev.get("ip_prefix")), ("ja4", ev.get("ja4"))):
                if ident:
                    self._add(dim, ident, ev, now)
        if len(self._ids) > self.max_identifiers:
            self._evict(now)

    def _add(self, dim: str, ident: str, ev: dict, now: float) -> None:
        entry = self._ids.get((dim, ident))
        if entry is None:
            entry = self._ids[(dim, ident)] = _Ident()
        site = ev["site_id"]
        st = entry.sites.get(site)
        if st is None:
            if len(entry.sites) >= MAX_SITES_PER_ID:
                for s in entry.sites.values():
                    s.decay_to(now, self.half_life_s)
                weakest = min(entry.sites, key=lambda k: entry.sites[k].n)
                del entry.sites[weakest]
            st = entry.sites[site] = _Stats(last=now)
        st.decay_to(now, self.half_life_s)
        st.n += 1.0
        if ev["bad"]:
            st.bad += 1.0
        if ev["hard"]:
            st.hard += 1.0

    def _evict(self, now: float) -> None:
        """Drop the lowest-volume identifiers down to 90% of the bound."""
        for entry in self._ids.values():
            for st in entry.sites.values():
                st.decay_to(now, self.half_life_s)
        keep = int(self.max_identifiers * 0.9)
        ranked = sorted(self._ids, key=lambda k: self._ids[k].volume())
        for key in ranked[: len(self._ids) - keep]:
            del self._ids[key]
            self.evicted += 1

    def snapshot(self) -> dict[str, int]:
        """Decay everything to now, prune dead entries, return {redis key: reputation}."""
        now = self._clock()
        out: dict[str, int] = {}
        dead: list[tuple[str, str]] = []
        for (dim, ident), entry in self._ids.items():
            for site in list(entry.sites):
                st = entry.sites[site]
                st.decay_to(now, self.half_life_s)
                if st.n < PRUNE_BELOW:
                    del entry.sites[site]
            if not entry.sites:
                dead.append((dim, ident))
                continue
            out[f"fp:rep:{dim}:{ident}"] = score_of(entry, self.min_sites)
        for key in dead:
            del self._ids[key]
        return out

    async def publish(self, redis) -> int:
        """Write every live aggregate to Redis with the 6 h TTL. Returns keys written.

        Uses one pipelined round trip when the client supports it. Raises on a
        Redis error; the consumer treats that as "try again next flush".
        """
        snap = self.snapshot()
        if not snap:
            return 0
        pipeline = getattr(redis, "pipeline", None)
        if callable(pipeline):
            pipe = pipeline(transaction=False)
            for key, value in snap.items():
                pipe.set(key, value, ex=self.ttl_s)
            await pipe.execute()
        else:
            for key, value in snap.items():
                await redis.set(key, value, ex=self.ttl_s)
        self.keys_written += len(snap)
        return len(snap)
