/**
 * Simulated visitors: header sets the testbed's server sends to itself.
 *
 * What is real and what is not:
 * - The User-Agent, Accept*, Sec-Fetch-* and crawler-* headers are exactly
 *   what the named client sends, so the declared-identity, header-shape,
 *   raw-tool and pay-per-crawl paths are exercised for real.
 * - The source IP is NOT real. Every request comes from this server's own
 *   address; the profiles set `X-Forwarded-For`, which the SDK believes
 *   because the testbed sets `trustedProxies` to every address on purpose
 *   (lib/config.ts). The decision API then verifies the IP it is told. In
 *   the sim lab the fixture ranges (RFC 5737 TEST-NET) make "verified GPTBot" reproducible;
 *   against a production decision API the real operator ranges apply and a
 *   TEST-NET address is simply "not verified". Nothing here can test whether
 *   your proxy chain forwards the right client address.
 * - TLS (JA4) is never seen by the SDK; the HTTP/2 fingerprint only via the
 *   `x-h2-fingerprint` proxy header, which one profile sets on purpose.
 */

export interface SimRequest {
  path: string;
  method?: "GET" | "POST";
  headers: Record<string, string>;
}

export interface VisitorProfile {
  id: string;
  label: string;
  /** One line under the button. */
  blurb: string;
  /** What the owner should expect to see, and what is real about it. */
  expect: string;
  /** The spoofed source address (X-Forwarded-For), unique per profile. */
  ip: string;
  group: "identity" | "tools" | "behaviour";
  requests: SimRequest[];
}

export const CHROME_UA =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36";
export const GPTBOT_UA =
  "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.2; +https://openai.com/gptbot";
export const CLAUDEBOT_UA =
  "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)";
export const GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)";
export const PYTHON_REQUESTS_UA = "python-requests/2.32.3";
export const SCRAPY_UA = "Scrapy/2.11.2 (+https://scrapy.org)";

/** Go net/http's HTTP/2 fingerprint (the decision API's seed list), on a browser UA. */
export const GO_H2_FINGERPRINT = "2:0;4:4194304;5:1048576;6:10485760|1073741824|0|a,m,p,s";

/**
 * Lab fixture addresses (sim/fixtures/bots-with-ranges.json): OpenAI
 * 203.0.113.0/26, Anthropic 203.0.113.64/26, Googlebot 198.51.100.0/25.
 * The other profiles use addresses outside every fixture range.
 */
export const IPS = {
  human: "192.0.2.77",
  gptbot: "203.0.113.9",
  claudebot: "203.0.113.70",
  googlebot: "198.51.100.5",
  gptbotSpoofed: "95.216.33.44",
  pythonRequests: "52.3.10.10",
  scrapy: "167.99.5.5",
  headless: "185.220.101.42",
  burst: "198.18.0.9",
  honeypot: "192.0.2.99",
  assetStarved: "192.0.2.123",
  paycrawl: "203.0.113.12",
  roundtrip: "192.0.2.200",
} as const;

function navigate(ua: string, path: string, extra: Record<string, string> = {}): SimRequest {
  return {
    path,
    headers: {
      "user-agent": ua,
      accept: "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
      "accept-language": "en-US,en;q=0.9",
      "accept-encoding": "gzip, deflate, br",
      "sec-fetch-dest": "document",
      "sec-fetch-mode": "navigate",
      "sec-fetch-site": "none",
      "sec-fetch-user": "?1",
      "upgrade-insecure-requests": "1",
      ...extra,
    },
  };
}

function asset(ua: string, path: string, dest: "style" | "image" | "script", referer: string): SimRequest {
  const accept =
    dest === "style" ? "text/css,*/*;q=0.1" : dest === "image" ? "image/avif,image/webp,image/svg+xml,*/*;q=0.8" : "*/*";
  return {
    path,
    headers: {
      "user-agent": ua,
      accept,
      "accept-language": "en-US,en;q=0.9",
      "accept-encoding": "gzip, deflate, br",
      referer,
      "sec-fetch-dest": dest,
      "sec-fetch-mode": "no-cors",
      "sec-fetch-site": "same-origin",
    },
  };
}

function crawl(ua: string, path: string, extra: Record<string, string> = {}): SimRequest {
  return {
    path,
    headers: { "user-agent": ua, accept: "*/*", "accept-encoding": "gzip, br", ...extra },
  };
}

/** A browser session: the page plus its three assets. */
export function humanSession(ip: string, path = "/blog/hello-world"): SimRequest[] {
  const referer = `http://testbed.local${path}`;
  return [
    navigate(CHROME_UA, path),
    asset(CHROME_UA, "/assets/site.css", "style", referer),
    asset(CHROME_UA, "/assets/logo.svg", "image", referer),
    asset(CHROME_UA, "/assets/app.js", "script", referer),
  ].map((r) => withIp(r, ip));
}

/**
 * The SDK caches verdicts per ip+ua for decide's ttl (60 s), so a client that
 * keeps one User-Agent reaches the decision API once a minute and the rate
 * and behaviour layers accumulate across minutes, not within one burst. The
 * repeated-request profiles vary a build number in the UA so every request
 * is decided; a real scraper rotating UAs gets the same treatment.
 */
export function varyUa(ua: string, n: number): string {
  return `${ua} build/${n}`;
}

function withIp(r: SimRequest, ip: string): SimRequest {
  return { ...r, headers: { ...r.headers, "x-forwarded-for": ip } };
}

export const PROFILES: VisitorProfile[] = [
  {
    id: "human",
    label: "Human browser",
    blurb: "Chrome: the page, then its stylesheet, logo and script.",
    expect:
      "allow, no family, low score. Four decisions: the navigation and three assets. Real: the header set. Not real: the address.",
    ip: IPS.human,
    group: "identity",
    requests: humanSession(IPS.human),
  },
  {
    id: "gptbot",
    label: "GPTBot (declared)",
    blurb: "OpenAI's crawler UA from the lab's OpenAI fixture range.",
    expect:
      "family openai:gptbot, verified in the lab (203.0.113.0/26). On /blog/* the Demo Site policy blocks ai_training: a 403 when the route is in enforce, a recorded block when in monitor. Outside the lab the address is unverified.",
    ip: IPS.gptbot,
    group: "identity",
    requests: [withIp(crawl(GPTBOT_UA, "/blog/hello-world"), IPS.gptbot)],
  },
  {
    id: "claudebot",
    label: "ClaudeBot",
    blurb: "Anthropic's crawler UA from the Anthropic fixture range.",
    expect: "family anthropic:claudebot, verified in the lab (203.0.113.64/26); the policy's ai_training action applies.",
    ip: IPS.claudebot,
    group: "identity",
    requests: [withIp(crawl(CLAUDEBOT_UA, "/docs/quickstart"), IPS.claudebot)],
  },
  {
    id: "googlebot",
    label: "Googlebot",
    blurb: "A verified search engine is always allowed.",
    expect: "family google:googlebot, verified in the lab (198.51.100.0/25), allow regardless of policy.",
    ip: IPS.googlebot,
    group: "identity",
    requests: [withIp(crawl(GOOGLEBOT_UA, "/pricing"), IPS.googlebot)],
  },
  {
    id: "gptbot-spoofed",
    label: "Spoofed GPTBot",
    blurb: "The GPTBot UA from a hosting-provider address outside OpenAI's ranges.",
    expect: "family spoofed:openai:gptbot, not verified, score 95+. This is the impersonator path and is real wherever the testbed runs.",
    ip: IPS.gptbotSpoofed,
    group: "identity",
    requests: [withIp(crawl(GPTBOT_UA, "/blog/hello-world"), IPS.gptbotSpoofed)],
  },
  {
    id: "python-requests",
    label: "python-requests",
    blurb: "A raw tool that names itself. Hits the JSON API.",
    expect:
      "family raw-tool or unknown with +50 raw-tool evidence; decided locally (fast path) only when the license carries a policy snapshot for raw tools, otherwise by the decision API.",
    ip: IPS.pythonRequests,
    group: "tools",
    requests: [
      withIp(
        { path: "/api/products", headers: { "user-agent": PYTHON_REQUESTS_UA, accept: "*/*", "accept-encoding": "gzip, deflate" } },
        IPS.pythonRequests
      ),
    ],
  },
  {
    id: "scrapy",
    label: "Scrapy",
    blurb: "A scraping framework walking the catalog.",
    expect: "raw-tool evidence like python-requests; three catalog pages in a row.",
    ip: IPS.scrapy,
    group: "tools",
    requests: [1, 2, 3].map((n) =>
      withIp(
        { path: `/catalog?page=${n}`, headers: { "user-agent": SCRAPY_UA, accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "accept-encoding": "gzip, deflate, br" } },
        IPS.scrapy
      )
    ),
  },
  {
    id: "headless",
    label: "Headless-ish client",
    blurb: "A Chrome UA with a bare header set and Go's HTTP/2 fingerprint.",
    expect:
      "no family; header-shape (+10/+8 for missing Accept-Language/Referer) and h2 fingerprint (+35: browser UA on a library fingerprint) evidence. With the client challenge enabled on this route and the route in enforce, the response is the proof-of-work page.",
    ip: IPS.headless,
    group: "tools",
    requests: [
      withIp(
        {
          path: "/blog/hello-world",
          headers: { "user-agent": CHROME_UA, accept: "text/html,*/*", "x-h2-fingerprint": GO_H2_FINGERPRINT },
        },
        IPS.headless
      ),
    ],
  },
  {
    id: "burst",
    label: "Burst of 50",
    blurb: "Fifty catalog requests from one address, as fast as the server takes them.",
    expect:
      "the per-IP rate layer: +10 from 30/min, +20 from 120/min; a limit verdict (429 in enforce) once the policy's rate action applies. The UA carries a build number per request so the SDK's per-ip+ua verdict cache does not absorb the burst.",
    ip: IPS.burst,
    group: "behaviour",
    requests: Array.from({ length: 50 }, (_, i) =>
      withIp(navigate(varyUa(CHROME_UA, i + 1), `/catalog?page=${(i % 6) + 1}`), IPS.burst)
    ),
  },
  {
    id: "honeypot",
    label: "Honeypot hit",
    blurb: "/wp-login.php, then an ordinary page from the same address.",
    expect:
      "+40 on the honeypot request (the decision API's embedded default list; this site serves an explanation page there), then +20 on the next request from the same address for an hour. The second request carries a different UA build number so it is decided, not served from the SDK's verdict cache.",
    ip: IPS.honeypot,
    group: "behaviour",
    requests: [
      navigate(varyUa(CHROME_UA, 1), "/wp-login.php"),
      navigate(varyUa(CHROME_UA, 2), "/blog/second-post"),
    ].map((r) => withIp(r, IPS.honeypot)),
  },
  {
    id: "asset-starved",
    label: "Asset-starved crawl",
    blurb: "Twelve product pages with a browser UA, never an asset.",
    expect: "+15 once ten or more HTML requests arrived with almost no asset fetches (10-minute window per address). UA build number varied per request, see the burst.",
    ip: IPS.assetStarved,
    group: "behaviour",
    requests: Array.from({ length: 12 }, (_, i) =>
      withIp(navigate(varyUa(CHROME_UA, i + 1), `/products/${i + 1}`), IPS.assetStarved)
    ),
  },
  {
    id: "paycrawl",
    label: "GPTBot paying",
    blurb: "Verified GPTBot declaring crawler-max-price: USD 0.01.",
    expect:
      "pay-per-crawl (beta): only when the policy charges ai_training. Then a charged allow (crawler-charged header, charged=true) instead of a 402; without the header the same crawler gets the 402 payment demand in enforce.",
    ip: IPS.paycrawl,
    group: "identity",
    requests: [
      withIp(crawl(GPTBOT_UA, "/blog/third-post", { "crawler-max-price": "USD 0.01" }), IPS.paycrawl),
      withIp(crawl(GPTBOT_UA, "/blog/third-post"), IPS.paycrawl),
    ],
  },
];

export function findProfile(id: string): VisitorProfile | undefined {
  return PROFILES.find((p) => p.id === id);
}

const BY_IP = new Map<string, VisitorProfile>(PROFILES.map((p) => [p.ip, p]));

/** The profile whose spoofed address a decision carries, if any. */
export function profileForIp(ip: string | null | undefined): VisitorProfile | undefined {
  return ip ? BY_IP.get(ip) : undefined;
}

/** The marked requests of the event round-trip check (`lib/checks.ts`). */
export function roundtripRequests(nonce: string, count = 20): SimRequest[] {
  return Array.from({ length: count }, () => withIp(navigate(CHROME_UA, `/blog/roundtrip-${nonce}`), IPS.roundtrip));
}
