/**
 * Fencepost — Cloudflare Worker template (copy-paste, standalone).
 *
 * This is a TEMPLATE, not a published package: copy it into your Worker
 * project and deploy with wrangler. It implements the same six Fencepost SDK
 * behaviours as @fencepost/node, talking to the same decision API via fetch:
 *
 *   1. extract          compact feature set from the inbound request
 *   2. fast-path        raw-tool UAs are decided locally (tables fast-path is
 *                       optional in Workers; the decide API covers the rest)
 *   3. decide           POST /v1/decide with a hard 25 ms timeout
 *   4. enforce          allow | limit | cache | tarpit | block
 *   5. report           batched, fire-and-forget events via ctx.waitUntil
 *   6. refresh-license  GET /v1/license, cached per isolate, 402 => no-op
 *
 * ABSOLUTE RULE: never throw on the request path. Fail-open always.
 *
 * Mode: a mode returned by the decision API (the route rule's mode set in the
 * dashboard) always wins. FENCEPOST_MODE ("monitor" default, or "enforce") is
 * only used when a decision carries none (fast-path, fail-open).
 * FENCEPOST_MODE = "off" is the kill switch: the Worker forwards every
 * request untouched, with no API calls, no events and no headers.
 *
 * wrangler.toml:
 *   [vars]
 *   FENCEPOST_API_URL = "https://api.fencepost.dev"
 *   FENCEPOST_MODE = "monitor"            # or "enforce", or "off"
 *   # FENCEPOST_ROUTES = "/blog/*,/docs/*"
 * Secret:
 *   wrangler secret put FENCEPOST_KEY
 */

export interface Env {
  FENCEPOST_KEY: string;
  FENCEPOST_API_URL?: string;
  FENCEPOST_MODE?: string; // "monitor" (default) | "enforce" | "off"
  FENCEPOST_ONERROR?: string; // "allow" (default) | "allow-flagged"
  FENCEPOST_ROUTES?: string; // comma-separated route patterns
  FENCEPOST_SITE?: string;
}

interface Ctx {
  waitUntil(promise: Promise<unknown>): void;
}

type Verdict = "allow" | "limit" | "cache" | "tarpit" | "block";

interface DecideResponse {
  verdict: Verdict;
  score?: number;
  family?: string | null;
  verified?: boolean;
  ttl?: number;
  reason?: string;
  status?: number;
  mode?: "monitor" | "enforce";
}

const DECIDE_TIMEOUT_MS = 25;
const TARPIT_MS = 2000; // never exceed 5000
const LICENSE_TTL_MS = 6 * 60 * 60 * 1000;
const JWT_FALLBACK_TTL_MS = 24 * 60 * 60 * 1000;

const RAW_TOOL_RE =
  /\b(python-requests|python-urllib|curl|libcurl|wget|go-http-client|scrapy|aiohttp|httpie)\b/i;

/* ------------------------------------------------------------------ */
/* license (behaviour 6) — cached per isolate                          */
/* ------------------------------------------------------------------ */

interface LicenseCache {
  jwt: string | null;
  rawToolVerdict: Verdict | null;
  fetchedAt: number;
  jwtExpiresAt: number;
  paymentRequired: boolean;
}

let license: LicenseCache | null = null;
let licenseInFlight: Promise<void> | null = null;
let lastWarnAt = 0;

function warnHourly(msg: string): void {
  const now = Date.now();
  if (now - lastWarnAt < 60 * 60 * 1000) return;
  lastWarnAt = now;
  console.warn(`[fencepost] ${msg}`);
}

function jwtExpiry(jwt: string): number | null {
  try {
    const payload = jwt.split(".")[1];
    if (!payload) return null;
    const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/")));
    return typeof json.exp === "number" ? json.exp * 1000 : null;
  } catch {
    return null;
  }
}

async function refreshLicense(env: Env, apiUrl: string): Promise<void> {
  try {
    const res = await fetch(`${apiUrl}/v1/license`, {
      headers: { authorization: `Bearer ${env.FENCEPOST_KEY}` },
    });
    if (res.status === 402) {
      license = {
        jwt: null,
        rawToolVerdict: null,
        fetchedAt: Date.now(),
        jwtExpiresAt: 0,
        paymentRequired: true,
      };
      warnHourly("license returned 402 (payment required); Worker is a no-op");
      return;
    }
    if (!res.ok) throw new Error(`license ${res.status}`);
    const body = (await res.json()) as {
      jwt?: string;
      policy?: { raw_tools?: Verdict };
    };
    if (typeof body.jwt !== "string") throw new Error("missing jwt");
    const now = Date.now();
    license = {
      jwt: body.jwt,
      rawToolVerdict: body.policy?.raw_tools ?? null,
      fetchedAt: now,
      jwtExpiresAt: jwtExpiry(body.jwt) ?? now + JWT_FALLBACK_TTL_MS,
      paymentRequired: false,
    };
  } catch {
    // Unreachable: keep whatever we have (fail-open).
  }
}

async function getJwt(env: Env, apiUrl: string, ctx: Ctx): Promise<string | null> {
  const now = Date.now();
  const stale = !license || now - license.fetchedAt > LICENSE_TTL_MS;
  if (stale && !licenseInFlight) {
    licenseInFlight = refreshLicense(env, apiUrl).finally(() => {
      licenseInFlight = null;
    });
    if (!license) {
      await licenseInFlight; // first request waits for the boot fetch
    } else {
      ctx.waitUntil(licenseInFlight); // refresh in the background
    }
  }
  if (!license || license.paymentRequired) return null;
  if (now >= license.jwtExpiresAt) {
    warnHourly("cached license jwt expired; requests pass through unfiltered");
    return null;
  }
  return license.jwt;
}

/* ------------------------------------------------------------------ */
/* extract (behaviour 1)                                               */
/* ------------------------------------------------------------------ */

const SELECTED_HEADERS = [
  "accept",
  "accept-language",
  "accept-encoding",
  "referer",
  "sec-fetch-dest",
  "sec-fetch-mode",
  "sec-fetch-site",
  "sec-fetch-user",
];

/**
 * Data-minimised Referer: only the HOST of a cross-site referer ("" when
 * absent, not http(s), or same-site). Never the path, query or full URL —
 * the same rule as @fencepost/node.
 */
function refererHost(referer: string | null, requestHost: string): string {
  try {
    if (!referer || referer.length > 4096) return "";
    const url = new URL(referer.trim());
    if (url.protocol !== "http:" && url.protocol !== "https:") return "";
    const norm = (h: string) => h.trim().toLowerCase().replace(/\.$/, "").replace(/^www\./, "");
    const host = norm(url.hostname);
    if (!host || host === norm(requestHost)) return "";
    return host;
  } catch {
    return "";
  }
}

function extract(request: Request) {
  const h = request.headers;
  const ip =
    h.get("cf-connecting-ip") ??
    h.get("x-forwarded-for")?.split(",")[0]?.trim() ??
    null;
  const hdr: Array<[string, string]> = [];
  for (const name of SELECTED_HEADERS) {
    const value = h.get(name);
    if (value !== null) hdr.push([name, value]);
  }
  let tok = h.get("x-fencepost-token");
  if (!tok) {
    const cookie = h.get("cookie");
    if (cookie) {
      for (const part of cookie.split(";")) {
        const eq = part.indexOf("=");
        if (eq !== -1 && part.slice(0, eq).trim() === "_fencepost") {
          tok = part.slice(eq + 1).trim() || null;
          break;
        }
      }
    }
  }
  return {
    ip,
    ua: h.get("user-agent"),
    hdr,
    path: new URL(request.url).pathname,
    method: request.method.toUpperCase(),
    tok,
  };
}

/* ------------------------------------------------------------------ */
/* routes                                                              */
/* ------------------------------------------------------------------ */

function matchesRoute(path: string, patterns: string[]): boolean {
  if (patterns.length === 0) return true;
  const segs = path.split("/").filter(Boolean);
  outer: for (const pattern of patterns) {
    const pat = pattern.trim().split("/").filter(Boolean);
    for (let i = 0; i < pat.length; i++) {
      const p = pat[i];
      const isLast = i === pat.length - 1;
      if (p === "*") {
        if (isLast) {
          if (segs.length >= i + 1) return true;
          continue outer;
        }
        if (i >= segs.length) continue outer;
        continue;
      }
      if (p && p.startsWith(":")) {
        if (p.endsWith("*")) return true;
        if (p.endsWith("+")) {
          if (segs.length >= i + 1) return true;
          continue outer;
        }
        if (i >= segs.length) continue outer;
        continue;
      }
      if (segs[i] !== p) continue outer;
    }
    if (segs.length === pat.length) return true;
  }
  return false;
}

/* ------------------------------------------------------------------ */
/* report (behaviour 5) — batched per isolate, fire-and-forget         */
/* ------------------------------------------------------------------ */

const eventQueue: unknown[] = [];
let allowCounter = 0;

function recordEvent(event: {
  verdict: Verdict;
  flagged?: boolean;
  [k: string]: unknown;
}, apiUrl: string, jwt: string, ctx: Ctx): void {
  try {
    let sampleRate = 1;
    if (event.verdict === "allow" && !event.flagged) {
      allowCounter += 1;
      if (allowCounter % 10 !== 1) return; // 1-in-10 sample for allows
      sampleRate = 10; // this kept row stands for the ten it was drawn from
    }
    eventQueue.push({ ...event, sample_rate: sampleRate });
    if (eventQueue.length >= 50) flushEvents(apiUrl, jwt, ctx);
    else ctx.waitUntil(scheduleFlush(apiUrl, jwt, ctx));
  } catch {
    /* never throws */
  }
}

let flushScheduled = false;
async function scheduleFlush(apiUrl: string, jwt: string, ctx: Ctx): Promise<void> {
  if (flushScheduled) return;
  flushScheduled = true;
  try {
    await new Promise((r) => setTimeout(r, 5000));
  } finally {
    flushScheduled = false;
    flushEvents(apiUrl, jwt, ctx);
  }
}

function flushEvents(apiUrl: string, jwt: string, ctx: Ctx): void {
  try {
    if (eventQueue.length === 0) return;
    const events = eventQueue.splice(0, eventQueue.length);
    ctx.waitUntil(
      fetch(`${apiUrl}/v1/events`, {
        method: "POST",
        headers: {
          authorization: `Bearer ${jwt}`,
          "content-type": "application/json",
        },
        body: JSON.stringify({ events }),
      }).catch(() => undefined)
    );
  } catch {
    /* never throws */
  }
}

/* ------------------------------------------------------------------ */
/* decide (behaviour 3) — hard 25 ms timeout                           */
/* ------------------------------------------------------------------ */

function requestId(): string {
  const B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";
  let t = Date.now();
  let time = "";
  for (let i = 0; i < 10; i++) {
    time = B32[t % 32] + time;
    t = Math.floor(t / 32);
  }
  let rand = "";
  for (let i = 0; i < 16; i++) rand += B32[Math.floor(Math.random() * 32)];
  return time + rand;
}

async function decide(
  apiUrl: string,
  jwt: string,
  site: string | null,
  rid: string,
  features: ReturnType<typeof extract>
): Promise<DecideResponse | null> {
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), DECIDE_TIMEOUT_MS);
    try {
      const res = await fetch(`${apiUrl}/v1/decide`, {
        method: "POST",
        signal: controller.signal,
        headers: {
          authorization: `Bearer ${jwt}`,
          "content-type": "application/json",
        },
        body: JSON.stringify({
          site,
          rid,
          ip: features.ip,
          method: features.method,
          path: features.path,
          ua: features.ua,
          hdr: features.hdr,
          ja4: null,
          tok: features.tok,
        }),
      });
      if (!res.ok) return null;
      const body = (await res.json()) as DecideResponse;
      return body && typeof body.verdict === "string" ? body : null;
    } finally {
      clearTimeout(timer);
    }
  } catch {
    return null; // timeout or network error -> fail-open
  }
}

/* ------------------------------------------------------------------ */
/* the worker                                                          */
/* ------------------------------------------------------------------ */

export default {
  async fetch(request: Request, env: Env, ctx: Ctx): Promise<Response> {
    try {
      return await handle(request, env, ctx);
    } catch {
      return fetch(request); // ABSOLUTE RULE: never break the request path
    }
  },
};

async function handle(request: Request, env: Env, ctx: Ctx): Promise<Response> {
  const configured = (env.FENCEPOST_MODE ?? "").trim().toLowerCase();
  // Kill switch: forward untouched — no license fetch, no decide, no events.
  if (configured === "off") return fetch(request);
  // Anything other than "enforce" (unset, a typo) is "monitor".
  const mode = configured === "enforce" ? "enforce" : "monitor";

  const apiUrl = (env.FENCEPOST_API_URL ?? "https://api.fencepost.dev").replace(
    /\/+$/,
    ""
  );
  const onError = env.FENCEPOST_ONERROR === "allow-flagged" ? "allow-flagged" : "allow";
  const routes = (env.FENCEPOST_ROUTES ?? "")
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  const path = new URL(request.url).pathname;
  if (!matchesRoute(path, routes)) return fetch(request); // bypass

  const jwt = await getJwt(env, apiUrl, ctx);
  if (!jwt) return fetch(request); // no-op (402 / expired / unreachable)

  const rid = requestId();
  const features = extract(request);

  // Fast path: raw tools decided locally from the policy snapshot.
  let result: DecideResponse | null = null;
  let flagged = false;
  let fastPath = false;
  if (
    features.ua &&
    RAW_TOOL_RE.test(features.ua) &&
    license?.rawToolVerdict
  ) {
    // Self-identified, but no operator vouches for it: not verified.
    result = { verdict: license.rawToolVerdict, family: "raw-tool", verified: false };
    fastPath = true;
  } else {
    result = await decide(apiUrl, jwt, env.FENCEPOST_SITE ?? null, rid, features);
    if (!result) {
      result = { verdict: "allow", reason: "decide-unavailable" };
      flagged = onError === "allow-flagged";
    }
  }

  // The decision API's mode (the dashboard's per-route mode) wins; the
  // configured mode is only the default for decisions without one.
  const effectiveMode =
    result.mode === "monitor" || result.mode === "enforce" ? result.mode : mode;

  recordEvent(
    {
      rid,
      ts: Date.now(),
      site: env.FENCEPOST_SITE,
      ip: features.ip,
      ua: features.ua,
      path: features.path,
      method: features.method,
      verdict: result.verdict,
      source: fastPath ? "fastpath" : "api",
      mode: effectiveMode,
      family: result.family,
      verified: result.verified ?? false,
      score: result.score,
      flagged: flagged || undefined,
      referer_host: refererHost(request.headers.get("referer"), new URL(request.url).hostname),
    },
    apiUrl,
    jwt,
    ctx
  );

  // Enforce (behaviour 4). In monitor mode, record only — never enforce.
  if (effectiveMode !== "enforce" || result.verdict === "allow") {
    const res = await fetch(request);
    return withHeader(res, "x-fencepost-request-id", rid);
  }

  switch (result.verdict) {
    case "limit":
      return new Response(`Too many requests. (fencepost request ${rid})\n`, {
        status: 429,
        headers: {
          "retry-after": String(result.ttl && result.ttl > 0 ? result.ttl : 60),
          "content-type": "text/plain; charset=utf-8",
          "x-fencepost-request-id": rid,
        },
      });
    case "cache": {
      const res = await fetch(request);
      const out = withHeader(res, "x-fencepost-request-id", rid);
      out.headers.set(
        "x-fencepost-cache-hint",
        String(result.ttl && result.ttl > 0 ? result.ttl : 1)
      );
      return out;
    }
    case "tarpit": {
      await new Promise((r) => setTimeout(r, Math.min(TARPIT_MS, 5000)));
      const res = await fetch(request);
      return withHeader(res, "x-fencepost-request-id", rid);
    }
    case "block":
      return new Response(`Access denied. (fencepost request ${rid})\n`, {
        status:
          typeof result.status === "number" && result.status >= 400
            ? result.status
            : 403,
        headers: {
          "content-type": "text/plain; charset=utf-8",
          "x-fencepost-request-id": rid,
        },
      });
    default: {
      const res = await fetch(request);
      return withHeader(res, "x-fencepost-request-id", rid);
    }
  }
}

function withHeader(res: Response, name: string, value: string): Response {
  try {
    const out = new Response(res.body, res);
    out.headers.set(name, value);
    return out;
  } catch {
    return res;
  }
}
