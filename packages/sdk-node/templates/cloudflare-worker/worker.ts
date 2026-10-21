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
 * Pay-per-crawl (beta): crawler-max-price / crawler-exact-price are forwarded
 * to the decision API; its `headers` map (crawler-* names only, safe values)
 * is set on a 402 and on a charged allow, and its `body` (<= 2 KB) is used
 * for the 402. Monitor mode never adds them.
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
  // Pay-per-crawl (beta), additive fields.
  headers?: Record<string, string>;
  body?: string;
  charged?: boolean;
  charge?: { outcome?: string };
}

const DECIDE_TIMEOUT_MS = 25;
// The license API is off the hot path: a fetch gets 5 s, and a request waits
// for the first one at most 500 ms (then it passes through and the fetch
// carries on in the background).
const LICENSE_TIMEOUT_MS = 5000;
const READY_TIMEOUT_MS = 500;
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
let lastAttemptAt = 0;
let readyBy = 0;
const LICENSE_RETRY_MS = 30_000; // a failed fetch is retried at most this often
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
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), LICENSE_TIMEOUT_MS);
  try {
    const res = await fetch(`${apiUrl}/v1/license`, {
      headers: { authorization: `Bearer ${env.FENCEPOST_KEY}` },
      signal: controller.signal,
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
    // Unreachable or timed out: keep whatever we have (fail-open).
  } finally {
    clearTimeout(timer);
  }
}

async function getJwt(env: Env, apiUrl: string, ctx: Ctx): Promise<string | null> {
  const now = Date.now();
  const stale = !license || now - license.fetchedAt > LICENSE_TTL_MS;
  if (stale && !licenseInFlight && now - lastAttemptAt >= LICENSE_RETRY_MS) {
    lastAttemptAt = now;
    if (!license) readyBy = now + READY_TIMEOUT_MS;
    licenseInFlight = refreshLicense(env, apiUrl).finally(() => {
      licenseInFlight = null;
    });
    ctx.waitUntil(licenseInFlight); // the fetch outlives this request if need be
  }
  const wait = readyBy - Date.now();
  if (!license && licenseInFlight && wait > 0) {
    // The first requests wait for the boot fetch, together at most
    // READY_TIMEOUT_MS: a hanging license API must not stall the site.
    let timer: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([
      licenseInFlight,
      new Promise<void>((resolve) => {
        timer = setTimeout(resolve, wait);
      }),
    ]);
    clearTimeout(timer);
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
  // Pay-per-crawl (beta): the price a crawler declares it will pay.
  "crawler-max-price",
  "crawler-exact-price",
  // Web Bot Auth (RFC 9421): forwarded verbatim so the decision API can
  // verify a signed agent. Absent on ordinary traffic.
  "signature",
  "signature-input",
  "signature-agent",
];

/* ------------------------------------------------------------------ */
/* pay-per-crawl (beta) — never trust the decide response's headers    */
/* ------------------------------------------------------------------ */

// Only crawler-* names (what decide documents), printable values without
// CR/LF, at most 8 of them: a decide response can never set Set-Cookie,
// Location or any other header.
const DECIDE_HEADER_NAME_RE = /^crawler-[a-z0-9-]{1,48}$/;
const SAFE_VALUE_RE = /^[\x20-\x7e\t]*$/;
const MAX_DECIDE_BODY_BYTES = 2048;

function safeDecideHeaders(raw: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return out;
  let n = 0;
  for (const [name, value] of Object.entries(raw as Record<string, unknown>)) {
    if (n >= 8) break;
    if (typeof value !== "string") continue;
    const key = name.toLowerCase();
    const v = value.trim();
    if (!DECIDE_HEADER_NAME_RE.test(key)) continue;
    if (v.length === 0 || v.length > 256 || !SAFE_VALUE_RE.test(v)) continue;
    out[key] = v;
    n += 1;
  }
  return out;
}

function safeDecideBody(raw: unknown): string | null {
  if (typeof raw !== "string" || raw.length === 0 || raw.includes("\u0000")) return null;
  return new TextEncoder().encode(raw).length <= MAX_DECIDE_BODY_BYTES ? raw : null;
}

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
  // The "cloudflare" trusted-proxy preset: Cloudflare sets cf-connecting-ip
  // on every request (wrangler dev too), and a client cannot. X-Forwarded-For
  // is never read here: its leftmost entry is whatever the client sent.
  const ip = h.get("cf-connecting-ip")?.trim() || null;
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
  // Only a signed request needs the host and query: the signature base
  // covers them, and it gets the path exactly as sent. Everything else
  // sends the data-minimised, normalised bare path.
  const url = new URL(request.url);
  const signed = h.get("signature-input") !== null;
  return {
    ip,
    ua: h.get("user-agent"),
    hdr,
    path: normalizePath(url.pathname),
    rawPath: signed ? url.pathname : null,
    method: request.method.toUpperCase(),
    tok,
    authority: signed ? url.host : null,
    query: signed && url.search.length > 1 ? url.search.slice(1) : null,
  };
}

/* ------------------------------------------------------------------ */
/* path normalisation (packages/testdata/paths.json, as @fencepost/node) */
/* ------------------------------------------------------------------ */

// "/%62log/x", "//blog//x" and "/a/../blog/x" are all "/blog/x": an encoding
// trick cannot dodge a route rule. Escapes that would change the path's
// structure (% / ? #) and control characters stay encoded.
const KEEP_ENCODED = new Set([0x25, 0x2f, 0x3f, 0x23]);

function hexValue(c: number): number {
  if (c >= 0x30 && c <= 0x39) return c - 0x30;
  if (c >= 0x41 && c <= 0x46) return c - 0x37;
  if (c >= 0x61 && c <= 0x66) return c - 0x57;
  return -1;
}

function utf8Length(bytes: number[], i: number): number {
  const b0 = bytes[i] as number;
  let n = 0;
  let lo = 0x80;
  let hi = 0xbf;
  if (b0 >= 0xc2 && b0 <= 0xdf) n = 2;
  else if (b0 >= 0xe0 && b0 <= 0xef) {
    n = 3;
    if (b0 === 0xe0) lo = 0xa0;
    if (b0 === 0xed) hi = 0x9f;
  } else if (b0 >= 0xf0 && b0 <= 0xf4) {
    n = 4;
    if (b0 === 0xf0) lo = 0x90;
    if (b0 === 0xf4) hi = 0x8f;
  } else return 0;
  if (i + n > bytes.length) return 0;
  for (let k = 1; k < n; k++) {
    const b = bytes[i + k] as number;
    if (b < (k === 1 ? lo : 0x80) || b > (k === 1 ? hi : 0xbf)) return 0;
  }
  return n;
}

function normalizePath(raw: string): string {
  try {
    if (!raw) return "/";
    const input = new TextEncoder().encode(raw);
    const bytes: number[] = [];
    const escaped: boolean[] = [];
    for (let i = 0; i < input.length; i++) {
      const b = input[i] as number;
      if (b === 0x25 && i + 2 < input.length) {
        const h = hexValue(input[i + 1] as number);
        const l = hexValue(input[i + 2] as number);
        if (h >= 0 && l >= 0) {
          bytes.push(h * 16 + l);
          escaped.push(true);
          i += 2;
          continue;
        }
      }
      bytes.push(b);
      escaped.push(false);
    }
    const pct = (b: number) => "%" + b.toString(16).toUpperCase().padStart(2, "0");
    let out = "";
    for (let i = 0; i < bytes.length; ) {
      const b = bytes[i] as number;
      if (b < 0x80) {
        const control = b < 0x20 || b === 0x7f;
        out += control || (escaped[i] && KEEP_ENCODED.has(b)) ? pct(b) : String.fromCharCode(b);
        i += 1;
        continue;
      }
      const n = utf8Length(bytes, i);
      if (n === 0) {
        out += pct(b);
        i += 1;
        continue;
      }
      out += new TextDecoder().decode(Uint8Array.from(bytes.slice(i, i + n)));
      i += n;
    }
    const segs = (out.startsWith("/") ? out : `/${out}`).split("/");
    const stack: string[] = [];
    let trailing = false;
    for (let i = 1; i < segs.length; i++) {
      const seg = segs[i] as string;
      const last = i === segs.length - 1;
      if (seg === "" || seg === "." || seg === "..") {
        if (seg === "..") stack.pop();
        if (last) trailing = true;
        continue;
      }
      stack.push(seg);
    }
    return stack.length === 0 ? "/" : `/${stack.join("/")}${trailing ? "/" : ""}`;
  } catch {
    return "/";
  }
}

/** The path as the client sent it (no query): Request.url keeps it encoded. */
function rawPath(request: Request): string {
  try {
    return new URL(request.url).pathname;
  } catch {
    return "/";
  }
}

/* ------------------------------------------------------------------ */
/* routes                                                              */
/* ------------------------------------------------------------------ */

// Case-insensitive, against the normalised path.
function matchesRoute(path: string, patterns: string[]): boolean {
  if (patterns.length === 0) return true;
  const segs = path.toLowerCase().split("/").filter(Boolean);
  outer: for (const pattern of patterns) {
    const pat = pattern.trim().toLowerCase().split("/").filter(Boolean);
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
  charged?: boolean;
  [k: string]: unknown;
}, apiUrl: string, jwt: string, ctx: Ctx): void {
  try {
    let sampleRate = 1;
    if (event.verdict === "allow" && !event.flagged && event.charged !== true) {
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
          path: `${features.rawPath ?? features.path}${features.query ? `?${features.query}` : ""}`,
          ua: features.ua,
          authority: features.authority ?? undefined,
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

  if (!matchesRoute(normalizePath(rawPath(request)), routes)) return fetch(request); // bypass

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

  // Pay-per-crawl: allowlisted headers, applied only when enforcing.
  const isCharge = result.charge != null || typeof result.charged === "boolean";
  const charged = isCharge ? result.charged === true : undefined;
  const extra = effectiveMode === "enforce" ? safeDecideHeaders(result.headers) : {};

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
      charged,
      referer_host: refererHost(request.headers.get("referer"), new URL(request.url).hostname),
    },
    apiUrl,
    jwt,
    ctx
  );

  // Enforce (behaviour 4). In monitor mode, record only — never enforce.
  if (effectiveMode !== "enforce" || result.verdict === "allow") {
    const res = await fetch(request);
    return withHeaders(res, { ...extra, "x-fencepost-request-id": rid });
  }

  switch (result.verdict) {
    case "limit":
      return new Response(`Too many requests. (fencepost request ${rid})\n`, {
        status: 429,
        headers: {
          "retry-after": String(result.ttl && result.ttl > 0 ? result.ttl : 60),
          ...extra,
          "content-type": "text/plain; charset=utf-8",
          "x-fencepost-request-id": rid,
        },
      });
    case "cache": {
      const res = await fetch(request);
      const out = withHeaders(res, { ...extra, "x-fencepost-request-id": rid });
      out.headers.set(
        "x-fencepost-cache-hint",
        String(result.ttl && result.ttl > 0 ? result.ttl : 1)
      );
      return out;
    }
    case "tarpit": {
      await new Promise((r) => setTimeout(r, Math.min(TARPIT_MS, 5000)));
      const res = await fetch(request);
      return withHeaders(res, { ...extra, "x-fencepost-request-id": rid });
    }
    case "block": {
      // A pay-per-crawl 402 carries decide's explanation; the request id
      // stays in the header and at the end of the body.
      const text = safeDecideBody(result.body);
      const body = text
        ? `${text}${text.endsWith("\n") ? "" : "\n"}(fencepost request ${rid})\n`
        : `Access denied. (fencepost request ${rid})\n`;
      return new Response(body, {
        status:
          typeof result.status === "number" && result.status >= 400
            ? result.status
            : 403,
        headers: {
          ...extra,
          "content-type": "text/plain; charset=utf-8",
          "x-fencepost-request-id": rid,
        },
      });
    }
    default: {
      const res = await fetch(request);
      return withHeaders(res, { ...extra, "x-fencepost-request-id": rid });
    }
  }
}

function withHeaders(res: Response, headers: Record<string, string>): Response {
  try {
    const out = new Response(res.body, res);
    for (const [name, value] of Object.entries(headers)) out.headers.set(name, value);
    return out;
  } catch {
    return res;
  }
}
