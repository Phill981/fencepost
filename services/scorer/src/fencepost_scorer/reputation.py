"""Rolling shared-reputation aggregates per ip_prefix / asn / ja4.

Formula
-------
For each identifier (dimension ``ip``, ``asn`` or ``ja4``) the tracker keeps
three exponentially decayed counters, updated on every flush:

  n     decayed request count (volume)
  bad   decayed count of requests with score >= 60
  hard  decayed count of requests whose verdict was ``block`` or ``limit``

Every row adds its ``sample_rate`` (not 1) to these counters. The SDKs keep
only 1-in-10 plain allows and mark each kept one ``sample_rate = 10``; every
non-allow and flagged allow is kept at ``sample_rate = 1``. Counting rows
would therefore over-state ``bad / n`` and ``hard / n`` ~10x for any key that
also carries real human traffic (a shared residential prefix, a popular ASN
or a browser JA4), and the damping constant K was meant in real requests.
Weighting makes both shares unbiased estimates of the real request mix. Rows
without ``sample_rate`` (pre-v0.2 producers) weigh 1, as before.

Decay is exponential with a configurable half-life (default ~2 h): before
counters are read or added to, they are multiplied by
``0.5 ** (dt / half_life)`` where ``dt`` is the time since the last update,
so an actor that stops misbehaving fades back toward 0 within a few hours.

The published reputation (0-100, higher = worse) is:

  bad_share  = bad / n
  hard_share = hard / n
  weight     = n / (n + K)          # volume damping, K = 20
  reputation = round(100 * weight * (0.6 * bad_share + 0.4 * hard_share))

``weight`` keeps a handful of bad requests from instantly condemning an
identifier: 5 events cap reputation at 20, ~180 events are needed to get
within 10% of the undamped share. A consistently clean actor scores 0; a
high-volume actor whose traffic is mostly score>=60 and blocked approaches
100.

Each flush the tracker recomputes every live identifier and writes
``fp:rep:ip:<ip_prefix>``, ``fp:rep:asn:<asn>`` and ``fp:rep:ja4:<ja4>`` to
Redis as plain integers with a 6 h TTL (refreshed on every write). Only these
aggregates are stored — no raw identifiers beyond the key itself, and no raw
events. Identifiers whose decayed volume falls below a floor are pruned (and
their key left to expire via TTL).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

log = logging.getLogger("scorer.reputation")

BAD_SCORE_THRESHOLD = 60
#: Mirrors consumer.MAX_SAMPLE_RATE (kept local to avoid an import cycle).
MAX_ROW_WEIGHT = 1000
HARD_VERDICTS = frozenset({"block", "limit"})
VOLUME_DAMPING_K = 20.0
BAD_WEIGHT = 0.6
HARD_WEIGHT = 0.4
PRUNE_BELOW = 0.05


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


def score_of(stats: _Stats) -> int:
    """Map decayed counters to a 0-100 reputation (higher = worse)."""
    if stats.n <= 0:
        return 0
    bad_share = stats.bad / stats.n
    hard_share = stats.hard / stats.n
    weight = stats.n / (stats.n + VOLUME_DAMPING_K)
    rep = round(100.0 * weight * (BAD_WEIGHT * bad_share + HARD_WEIGHT * hard_share))
    return max(0, min(100, rep))


def row_weight(row: dict) -> float:
    """How many real requests ``row`` stands for (its ``sample_rate``, default 1)."""
    rate = row.get("sample_rate", 1)
    if isinstance(rate, bool) or not isinstance(rate, int | float) or rate != rate:
        return 1.0
    return float(min(max(rate, 1), MAX_ROW_WEIGHT))


def _identifiers(row: dict) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    ip = row.get("ip_prefix")
    if isinstance(ip, str) and ip:
        out.append(("ip", ip))
    asn = row.get("asn")
    if isinstance(asn, int) and asn > 0:
        out.append(("asn", str(asn)))
    ja4 = row.get("ja4")
    if isinstance(ja4, str) and ja4:
        out.append(("ja4", ja4))
    return out


class ReputationTracker:
    def __init__(
        self,
        *,
        half_life_s: float = 2 * 3600.0,
        ttl_s: int = 6 * 3600,
        clock=time.time,
    ) -> None:
        self.half_life_s = half_life_s
        self.ttl_s = ttl_s
        self._clock = clock
        self._stats: dict[tuple[str, str], _Stats] = {}
        self.keys_written = 0
        self.publish_failures = 0

    def ingest(self, rows: list[dict]) -> None:
        now = self._clock()
        for row in rows:
            score = row.get("score")
            verdict = row.get("verdict")
            is_bad = isinstance(score, int) and score >= BAD_SCORE_THRESHOLD
            is_hard = verdict in HARD_VERDICTS
            w = row_weight(row)  # weighted by sample_rate: see module docstring
            for dim, ident in _identifiers(row):
                st = self._stats.get((dim, ident))
                if st is None:
                    st = self._stats[(dim, ident)] = _Stats(last=now)
                st.decay_to(now, self.half_life_s)
                st.n += w
                if is_bad:
                    st.bad += w
                if is_hard:
                    st.hard += w

    def snapshot(self) -> dict[str, int]:
        """Decay everything to now, prune dead entries, return {redis key: reputation}."""
        now = self._clock()
        out: dict[str, int] = {}
        dead: list[tuple[str, str]] = []
        for (dim, ident), st in self._stats.items():
            st.decay_to(now, self.half_life_s)
            if st.n < PRUNE_BELOW:
                dead.append((dim, ident))
                continue
            out[f"fp:rep:{dim}:{ident}"] = score_of(st)
        for key in dead:
            del self._stats[key]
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
