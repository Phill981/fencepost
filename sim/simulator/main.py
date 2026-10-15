"""Fencepost SIMULATION LAB traffic generator.

Acts like a fleet of SDK-instrumented edge servers: every simulated request is
POSTed to the decision API (/v1/decide) with the Appendix-B body, and verdicts
are reported back via /v1/events batches shaped exactly like the ClickHouse
`events` columns (the decide service forwards schema-shaped rows verbatim as
JSONEachRow). Rows carry `sample_rate` (10 for a sampled allow, else 1) and
`referer_host` (cross-site Referer host only; ~5% of human visits come from
AI assistants: chatgpt.com, perplexity.ai, claude.ai, gemini.google.com).

Env:
  FENCEPOST_API   decide base URL (default http://decide:8080)
  FENCEPOST_KEY   secret key for /v1/license (default fp_test_dev)
  SIM_RPS         target requests/second (default 8)
  SIM_SCENARIO    mixed | bots_only | attack (default mixed)
  SIM_DURATION    seconds to run; empty = forever
  SIM_PAY_FRACTION  share of verified-GPTBot requests sending crawler-max-price (default 0.3)
  SIM_PAY_MAX_PRICE the declared ceiling (default "USD 0.01")

Never crashes on network errors; refreshes the license JWT on 401/expiry.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import os
import random
import signal
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

API = os.environ.get("FENCEPOST_API", "http://decide:8080").rstrip("/")
KEY = os.environ.get("FENCEPOST_KEY", "fp_test_dev")
RPS = float(os.environ.get("SIM_RPS", "8") or 8)
SCENARIO = os.environ.get("SIM_SCENARIO", "mixed").strip() or "mixed"
DURATION = os.environ.get("SIM_DURATION", "").strip()

EVENT_FLUSH_SECONDS = 3.0
SUMMARY_EVERY_SECONDS = 10.0
ALLOW_SAMPLE_1_IN = 10  # mirror the SDKs: report 1-in-10 allows, all non-allows

def log(msg: str) -> None:
    print(f"{datetime.now(timezone.utc).strftime('%H:%M:%S')} sim {msg}", flush=True)


def rid() -> str:
    return f"{int(time.time() * 1000):011x}{random.randrange(16 ** 15):015x}"


def ua_hash(ua: str) -> int:
    return int(hashlib.sha256(ua.encode()).hexdigest()[:16], 16)


def ip_prefix(ip: str) -> str:
    return ".".join(ip.split(".")[:3]) + ".0/24"


# --------------------------------------------------------------------------
# Profiles
# --------------------------------------------------------------------------

CHROME_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
)
CHROME_WIN_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
SAFARI_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.6 Safari/605.1.15"
)
FIREFOX_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"

HUMAN_ROUTES = ["/", "/pricing", "/docs", "/docs/quickstart", "/blog", "/blog/hello-world",
                "/blog/launch", "/about", "/docs/api", "/pricing"]

# Residential-looking source pools (deliberately outside the decide service's
# datacenter seed CIDRs and outside the TEST-NET bot fixture ranges).
RESIDENTIAL_POOLS = ["73.63", "81.152", "92.184", "109.40", "86.146", "70.112", "94.12"]


@dataclass
class Req:
    ip: str
    ua: str
    method: str
    path: str
    hdr: list[list[str]]
    ja4: str
    asn: int
    country: str
    referer_host: str = ""


@dataclass
class Profile:
    name: str
    make: object  # () -> Req
    state: dict = field(default_factory=dict)


def browser_headers(ua: str, referer: str | None) -> list[list[str]]:
    hdr = [
        ["accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"],
        ["accept-language", random.choice(["en-US,en;q=0.9", "en-GB,en;q=0.8", "de-DE,de;q=0.9,en;q=0.6"])],
        ["accept-encoding", "gzip, deflate, br"],
    ]
    if referer:
        hdr.append(["referer", referer])
    hdr.append(["user-agent", ua])
    return hdr


#: The simulated site's own host: referers from it are same-site, not referrals.
SITE_HOST = "demo.fencepost.dev"

#: Human referer mix: (probability, referer URL or None for direct). ~5% of
#: human visits arrive from AI assistants (the share the visibility screen's
#: "Referrals from AI assistants" panel reports), the rest from search, social,
#: same-site navigation or nothing at all. Full URLs on purpose: the SDKs (and
#: this simulator, mirroring them) keep only the host.
HUMAN_REFERERS: list[tuple[float, str | None]] = [
    (0.022, "https://chatgpt.com/"),
    (0.013, "https://www.perplexity.ai/search/how-to-block-ai-scrapers-q8Zt1"),
    (0.008, "https://claude.ai/"),
    (0.007, "https://gemini.google.com/app/3f9c1a"),
    (0.180, "https://www.google.com/"),
    (0.030, "https://news.ycombinator.com/item?id=41234567"),
    (0.020, "https://duckduckgo.com/"),
    (0.020, "https://www.bing.com/search?q=fencepost"),
    (0.400, "https://demo.fencepost.dev/blog"),  # same-site navigation
]  # remainder (~30%): direct, no Referer


def pick_referer() -> str | None:
    r = random.random()
    for p, url in HUMAN_REFERERS:
        if r < p:
            return url
        r -= p
    return None


def referer_host(referer: str | None, request_host: str | None) -> str:
    """Cross-site Referer HOST only (same rules as the SDKs' refererHost)."""
    if not referer:
        return ""
    try:
        parts = urlsplit(referer)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https"):
        return ""
    host = (parts.hostname or "").lower().removesuffix(".").removeprefix("www.")
    own = (request_host or "").lower().split(":")[0].removeprefix("www.")
    return "" if not host or host == own else host


def make_human(state: dict) -> Req:
    # A sticky pool of ~40 "visitors": same IP+UA across their session.
    visitors = state.setdefault("visitors", [])
    if len(visitors) < 40:
        pool = random.choice(RESIDENTIAL_POOLS)
        visitors.append({
            "ip": f"{pool}.{random.randrange(256)}.{random.randrange(1, 255)}",
            "ua": random.choice([CHROME_UA, CHROME_WIN_UA, SAFARI_UA, FIREFOX_UA]),
            "ja4": f"t13d1516h2_{random.randrange(16**8):08x}_{random.randrange(16**8):08x}",
        })
    v = random.choice(visitors)
    path = random.choice(HUMAN_ROUTES)
    referer = pick_referer()
    if referer and "chatgpt.com" in referer:
        path += "?utm_source=chatgpt.com"  # what ChatGPT appends to cited links
    return Req(ip=v["ip"], ua=v["ua"], method="GET", path=path,
               hdr=browser_headers(v["ua"], referer), ja4=v["ja4"],
               asn=random.choice([7922, 2856, 3215, 3320]), country=random.choice(["US", "GB", "DE", "FR"]),
               referer_host=referer_host(referer, SITE_HOST))


def crawler_headers(ua: str) -> list[list[str]]:
    return [["accept", "*/*"], ["accept-encoding", "gzip, br"], ["user-agent", ua]]


# Pay-per-crawl (beta): the share of verified-GPTBot requests that declare a
# price ceiling (Cloudflare-style `crawler-max-price`). Only matters when the
# site policy charges ai_training; otherwise decide ignores the header.
PAY_FRACTION = float(os.environ.get("SIM_PAY_FRACTION", "0.3"))
PAY_MAX_PRICE = os.environ.get("SIM_PAY_MAX_PRICE", "USD 0.01")


def make_crawler(ua: str, ip_base: str, ip_lo: int, ip_hi: int, routes_fn, asn: int, country: str,
                 pay_fraction: float = 0.0):
    def make(state: dict) -> Req:
        ip = f"{ip_base}.{random.randrange(ip_lo, ip_hi)}"
        hdr = crawler_headers(ua)
        if pay_fraction > 0 and random.random() < pay_fraction:
            hdr.append(["crawler-max-price", PAY_MAX_PRICE])
        return Req(ip=ip, ua=ua, method="GET", path=routes_fn(state),
                   hdr=hdr, ja4="t13d301000_crawler0_00000000",
                   asn=asn, country=country)
    return make


def blog_breadth_first(state: dict) -> str:
    """Crawl /blog breadth-first: index first, then post pages in order."""
    n = state.setdefault("n", 0)
    state["n"] = n + 1
    if n % 25 == 0:
        return "/blog"
    return f"/blog/post-{n % 200}"


def site_sweep(state: dict) -> str:
    pages = ["/", "/blog", "/blog/post-1", "/blog/post-2", "/docs", "/docs/api",
             "/pricing", "/about", "/blog/post-3"]
    n = state.setdefault("n", 0)
    state["n"] = n + 1
    return pages[n % len(pages)]


GPTBOT_UA = ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); "
             "compatible; GPTBot/1.2; +https://openai.com/gptbot")
CLAUDEBOT_UA = ("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; "
                "compatible; ClaudeBot/1.0; +claudebot@anthropic.com)")
PERPLEXITY_UA = ("Mozilla/5.0 (compatible; PerplexityBot/1.0; "
                 "+https://perplexity.ai/perplexitybot)")
GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
BYTESPIDER_UA = ("Mozilla/5.0 (Linux; Android 5.0) AppleWebKit/537.36 (KHTML, like Gecko) "
                 "Mobile Safari/537.36 (compatible; Bytespider; spider-feedback@bytedance.com)")

RAW_TOOL_UAS = ["curl/8.7.1", "python-requests/2.32.3", "Go-http-client/2.0",
                "Scrapy/2.11.2 (+https://scrapy.org)"]
RAW_ROUTES = ["/api/public/users", "/api/public/status", "/api/public/search?q=fencepost",
              "/api/public/items", "/api/public/export"]


def make_raw_tool(state: dict) -> Req:
    ua = random.choice(RAW_TOOL_UAS)
    # Cloud-ish sources (inside the decide datacenter seed list on purpose).
    ip = random.choice([f"52.3.{random.randrange(256)}.{random.randrange(1, 255)}",
                        f"167.99.{random.randrange(256)}.{random.randrange(1, 255)}",
                        f"34.90.{random.randrange(256)}.{random.randrange(1, 255)}"])
    return Req(ip=ip, ua=ua, method=random.choice(["GET", "GET", "GET", "POST"]),
               path=random.choice(RAW_ROUTES), hdr=[["accept", "*/*"], ["user-agent", ua]],
               ja4="t13d201000_rawtool0_00000000", asn=random.choice([14618, 14061, 396982]),
               country="US")


def make_impersonator(state: dict) -> Req:
    """GPTBot UA from a Hetzner-style IP: outside the fixture's OpenAI range,
    so the decision API must classify it spoofed with a high score."""
    ip = f"95.216.{random.randrange(256)}.{random.randrange(1, 255)}"
    return Req(ip=ip, ua=GPTBOT_UA, method="GET", path=blog_breadth_first(state),
               hdr=crawler_headers(GPTBOT_UA), ja4="t13d301000_spoofed0_00000000",
               asn=24940, country="FI")


ROTATOR_UAS = [CHROME_UA, CHROME_WIN_UA, SAFARI_UA, FIREFOX_UA,
               "Mozilla/5.0 (iPhone; CPU iPhone OS 17_6 like Mac OS X) AppleWebKit/605.1.15 "
               "(KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1",
               "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/127.0.0.0 Mobile Safari/537.36"]


def make_rotator(state: dict) -> Req:
    """One IP + one JA4, rotating browser UAs at high rate (scraper evasion)."""
    ua = random.choice(ROTATOR_UAS)
    path = random.choice(HUMAN_ROUTES + ["/blog/post-%d" % random.randrange(200)])
    # Bare header set: no accept-language / referer -> header-shape evidence.
    return Req(ip="185.220.101.42", ua=ua, method="GET", path=path,
               hdr=[["accept", "*/*"], ["user-agent", ua]],
               ja4="t13d1715h2_5b57614c22b0_3d5424432f57", asn=208294, country="NL")


def build_profiles() -> dict[str, Profile]:
    return {
        "human_browser": Profile("human_browser", make_human),
        "googlebot_verified": Profile(
            "googlebot_verified",
            make_crawler(GOOGLEBOT_UA, "198.51.100", 1, 126, site_sweep, 15169, "US")),
        "gptbot_verified": Profile(
            "gptbot_verified",
            make_crawler(GPTBOT_UA, "203.0.113", 1, 62, blog_breadth_first, 20473, "US",
                         pay_fraction=PAY_FRACTION)),
        "claudebot_verified": Profile(
            "claudebot_verified",
            make_crawler(CLAUDEBOT_UA, "203.0.113", 65, 126, site_sweep, 399358, "US")),
        "perplexitybot_verified": Profile(
            "perplexitybot_verified",
            make_crawler(PERPLEXITY_UA, "203.0.113", 129, 190, site_sweep, 396982, "US")),
        "gptbot_impersonator": Profile("gptbot_impersonator", make_impersonator),
        "bytespider": Profile(
            "bytespider",
            make_crawler(BYTESPIDER_UA, "110.249", 1, 255, site_sweep, 4134, "CN")),
        "raw_tools": Profile("raw_tools", make_raw_tool),
        "ua_rotator": Profile("ua_rotator", make_rotator),
    }


SCENARIOS: dict[str, dict[str, int]] = {
    "mixed": {
        "human_browser": 52, "googlebot_verified": 8, "gptbot_verified": 8,
        "claudebot_verified": 6, "perplexitybot_verified": 5, "gptbot_impersonator": 5,
        "bytespider": 4, "raw_tools": 6, "ua_rotator": 6,
    },
    "bots_only": {
        "googlebot_verified": 16, "gptbot_verified": 20, "claudebot_verified": 14,
        "perplexitybot_verified": 12, "gptbot_impersonator": 12, "bytespider": 10,
        "raw_tools": 8, "ua_rotator": 8,
    },
    # Heavy burst of impersonator + rotator (3x the configured RPS).
    "attack": {
        "gptbot_impersonator": 40, "ua_rotator": 40, "raw_tools": 15, "human_browser": 5,
    },
}


# --------------------------------------------------------------------------
# Fleet
# --------------------------------------------------------------------------

class Fleet:
    def __init__(self) -> None:
        self.client = httpx.AsyncClient(base_url=API, timeout=httpx.Timeout(3.0))
        self.jwt: str | None = None
        self.site: str = "unknown"
        self.jwt_exp: float = 0.0
        self.pending_events: list[dict] = []
        self.sent = 0
        self.errors = 0
        self.events_shipped = 0
        self.verdicts: Counter[str] = Counter()
        self.profiles = build_profiles()
        weights = SCENARIOS.get(SCENARIO, SCENARIOS["mixed"])
        self.names = list(weights)
        self.weights = [weights[n] for n in self.names]
        self.rps = RPS * (3.0 if SCENARIO == "attack" else 1.0)

    # -- license ----------------------------------------------------------

    async def refresh_license(self) -> bool:
        try:
            r = await self.client.get("/v1/license", headers={"Authorization": f"Bearer {KEY}"})
            if r.status_code != 200:
                log(f"license refresh failed: HTTP {r.status_code} {r.text[:120]}")
                return False
            self.jwt = r.json()["jwt"]
            payload = self.jwt.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            claims = json.loads(base64.urlsafe_b64decode(payload))
            self.site = claims.get("site", "unknown")
            self.jwt_exp = float(claims.get("exp", time.time() + 3600))
            log(f"license ok: site={self.site} plan={claims.get('plan')} "
                f"tables={claims.get('tables')}")
            return True
        except Exception as exc:  # noqa: BLE001 - never crash the fleet
            log(f"license refresh error: {exc!r}")
            return False

    async def ensure_license(self) -> bool:
        if self.jwt and time.time() < self.jwt_exp - 300:
            return True
        for backoff in (0, 1, 2, 5, 10, 20, 30):
            if backoff:
                await asyncio.sleep(backoff)
            if await self.refresh_license():
                return True
        return False

    # -- decide + events ---------------------------------------------------

    async def one_request(self) -> None:
        name = random.choices(self.names, weights=self.weights, k=1)[0]
        prof = self.profiles[name]
        req: Req = prof.make(prof.state)
        request_id = rid()
        body = {
            "site": self.site, "rid": request_id, "ip": req.ip, "method": req.method,
            "path": req.path, "ua": req.ua, "hdr": req.hdr, "ja4": req.ja4, "tok": None,
        }
        t0 = time.perf_counter()
        try:
            r = await self.client.post("/v1/decide", json=body,
                                       headers={"Authorization": f"Bearer {self.jwt}"})
            if r.status_code == 401:
                self.jwt = None
                await self.ensure_license()
                r = await self.client.post("/v1/decide", json=body,
                                           headers={"Authorization": f"Bearer {self.jwt}"})
            r.raise_for_status()
            verdict = r.json()
        except Exception as exc:  # noqa: BLE001
            self.errors += 1
            if self.errors % 25 == 1:
                log(f"decide error ({name}): {exc!r}")
            return
        latency_us = max(int((time.perf_counter() - t0) * 1e6), 1)

        self.sent += 1
        self.verdicts[f"{name}:{verdict.get('verdict', '?')}"] += 1

        # SDK-style sampling: all non-allows, 1-in-10 allows. Each row records
        # how many requests it stands for, so aggregates can scale back up.
        sample_rate = 1
        if verdict.get("verdict") == "allow":
            if random.randrange(ALLOW_SAMPLE_1_IN) != 0:
                return
            sample_rate = ALLOW_SAMPLE_1_IN
        now = datetime.now(timezone.utc)
        self.pending_events.append({
            "ts": now.strftime("%Y-%m-%d %H:%M:%S.") + f"{now.microsecond // 1000:03d}",
            "site_id": self.site,
            "request_id": request_id,
            "route": req.path.split("?")[0],
            "method": req.method,
            "status": int(verdict.get("status", 200)),
            "family": verdict.get("family", "unknown"),
            "verified": 1 if verdict.get("verified") else 0,
            "score": int(verdict.get("score", 0)),
            "verdict": verdict.get("verdict", "allow"),
            "mode": verdict.get("mode", "monitor"),
            "ip_prefix": ip_prefix(req.ip),
            "asn": req.asn,
            "country": req.country,
            "ja4": req.ja4,
            "ua_hash": ua_hash(req.ua),
            "latency_us": latency_us,
            "fastpath": 0,
            "referer_host": req.referer_host,
            "sample_rate": sample_rate,
        })

    async def flush_events(self) -> None:
        while True:
            await asyncio.sleep(EVENT_FLUSH_SECONDS)
            if not self.pending_events or not self.jwt:
                continue
            batch, self.pending_events = self.pending_events, []
            try:
                r = await self.client.post("/v1/events", json=batch,
                                           headers={"Authorization": f"Bearer {self.jwt}"})
                if r.status_code == 401:
                    await self.ensure_license()
                    r = await self.client.post("/v1/events", json=batch,
                                               headers={"Authorization": f"Bearer {self.jwt}"})
                if r.status_code == 202:
                    self.events_shipped += len(batch)
                else:
                    log(f"events batch rejected: HTTP {r.status_code}")
            except Exception as exc:  # noqa: BLE001
                log(f"events flush error (kept {len(batch)} rows): {exc!r}")
                self.pending_events = batch + self.pending_events
                self.pending_events = self.pending_events[-5000:]

    async def summarize(self) -> None:
        while True:
            await asyncio.sleep(SUMMARY_EVERY_SECONDS)
            top = " ".join(f"{k}={v}" for k, v in sorted(self.verdicts.items()))
            log(f"scenario={SCENARIO} sent={self.sent} errors={self.errors} "
                f"events_shipped={self.events_shipped} | {top}")

    async def run(self) -> None:
        log(f"starting: api={API} scenario={SCENARIO} rps={self.rps:g} "
            f"duration={DURATION or 'forever'}")
        if not await self.ensure_license():
            log("could not obtain a license after retries; continuing to retry")
        asyncio.ensure_future(self.flush_events())
        asyncio.ensure_future(self.summarize())

        deadline = time.time() + float(DURATION) if DURATION else None
        while deadline is None or time.time() < deadline:
            if not await self.ensure_license():
                continue
            # Mild diurnal-ish modulation + per-request jitter so humans look bursty.
            hour_factor = 0.75 + 0.5 * math.sin(time.time() / 3600.0)
            interval = 1.0 / max(self.rps * hour_factor, 0.5)
            asyncio.ensure_future(self.one_request())
            await asyncio.sleep(interval * random.uniform(0.4, 1.6))

        log(f"duration reached; final: sent={self.sent} errors={self.errors}")
        await asyncio.sleep(EVENT_FLUSH_SECONDS + 1)
        await self.client.aclose()


def main() -> None:
    loop = asyncio.new_event_loop()
    fleet = Fleet()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, loop.stop)
        except NotImplementedError:
            pass
    try:
        loop.run_until_complete(fleet.run())
    except RuntimeError:
        pass  # loop.stop() during run_until_complete
    sys.exit(0)


if __name__ == "__main__":
    main()
