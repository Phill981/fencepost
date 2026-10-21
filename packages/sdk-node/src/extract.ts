import { peerClientIp, resolveClientIp, type TrustConfig } from "./clientip.js";
import { normalizePath } from "./path.js";
import { h2Fingerprint } from "./h2.js";
import type { Features, H2Options, HeadersInput, IncomingRequestLike } from "./types.js";

/** Selected headers, extracted in this fixed order when present. */
const SELECTED_HEADERS = [
  "accept",
  "accept-language",
  "accept-encoding",
  "referer",
  "sec-fetch-dest",
  "sec-fetch-mode",
  "sec-fetch-site",
  "sec-fetch-user",
  // Web Bot Auth (RFC 9421): forwarded verbatim so the decision API can
  // verify a signed crawler. Absent on ordinary traffic.
  "signature",
  "signature-input",
  "signature-agent",
  // Pay-per-crawl (beta): the price a crawler declares it will pay, forwarded
  // verbatim so the decision API can let it through. Absent otherwise.
  "crawler-max-price",
  "crawler-exact-price",
] as const;

const TOKEN_HEADER = "x-fencepost-token";
const TOKEN_COOKIE = "_fencepost";

type Getter = (name: string) => string | null;

function headerGetter(headers: HeadersInput | undefined): Getter {
  if (!headers) return () => null;
  // Headers-like (fetch Headers, NextRequest headers, ...)
  if (typeof (headers as { get?: unknown }).get === "function") {
    const h = headers as { get(name: string): string | null };
    return (name) => {
      try {
        return h.get(name) ?? null;
      } catch {
        return null;
      }
    };
  }
  // Array of [name, value] pairs
  if (Array.isArray(headers)) {
    const map = new Map<string, string>();
    for (const pair of headers) {
      if (Array.isArray(pair) && typeof pair[0] === "string") {
        const key = pair[0].toLowerCase();
        if (!map.has(key) && typeof pair[1] === "string") map.set(key, pair[1]);
      }
    }
    return (name) => map.get(name.toLowerCase()) ?? null;
  }
  // Plain object (Node IncomingMessage.headers style)
  const record = headers as Record<string, string | string[] | undefined>;
  const lower = new Map<string, string>();
  for (const [key, value] of Object.entries(record)) {
    const v = Array.isArray(value) ? value[0] : value;
    if (typeof v === "string") lower.set(key.toLowerCase(), v);
  }
  return (name) => lower.get(name.toLowerCase()) ?? null;
}

/** Every value of a header, in request order (fetch Headers joins them already). */
export function headerValues(headers: HeadersInput | undefined, name: string): string[] {
  if (!headers) return [];
  try {
    if (typeof (headers as { get?: unknown }).get === "function") {
      const v = (headers as { get(name: string): string | null }).get(name);
      return typeof v === "string" ? [v] : [];
    }
    const out: string[] = [];
    if (Array.isArray(headers)) {
      for (const pair of headers) {
        if (Array.isArray(pair) && typeof pair[0] === "string" && pair[0].toLowerCase() === name) {
          if (typeof pair[1] === "string") out.push(pair[1]);
        }
      }
      return out;
    }
    for (const [key, value] of Object.entries(headers)) {
      if (key.toLowerCase() !== name) continue;
      for (const v of Array.isArray(value) ? value : [value]) {
        if (typeof v === "string") out.push(v);
      }
    }
    return out;
  } catch {
    return [];
  }
}

function cookieValue(cookieHeader: string | null, name: string): string | null {
  if (!cookieHeader) return null;
  for (const part of cookieHeader.split(";")) {
    const eq = part.indexOf("=");
    if (eq === -1) continue;
    if (part.slice(0, eq).trim() === name) {
      const value = part.slice(eq + 1).trim();
      return value.length > 0 ? value : null;
    }
  }
  return null;
}

function cutQuery(target: string): string {
  const end = target.search(/[?#]/);
  return end === -1 ? target : target.slice(0, end);
}

/**
 * The path as the server handed it over (no query), not normalised. Only a
 * Web Bot Auth signed request sends it: the signature covers the exact path.
 */
export function rawRequestPath(req: IncomingRequestLike): string {
  if (typeof req.path === "string" && req.path.length > 0) return cutQuery(req.path);
  if (typeof req.url === "string" && req.url.length > 0) {
    // Origin-form ("/a?b") is taken as is: URL parsing would read "//host/x"
    // as another host. Absolute-form ("http://h/a") goes through URL.
    if (req.url.startsWith("/")) return cutQuery(req.url);
    try {
      return new URL(req.url).pathname;
    } catch {
      /* fall through */
    }
  }
  return "/";
}

/** The normalised request path (packages/testdata/paths.json). */
export function resolvePath(req: IncomingRequestLike): string {
  return normalizePath(rawRequestPath(req));
}

/** The query string of the request, without the leading "?". */
export function resolveQuery(req: IncomingRequestLike): string | null {
  const raw =
    typeof req.path === "string" && req.path.includes("?")
      ? req.path
      : typeof req.url === "string"
        ? req.url
        : "";
  const q = raw.indexOf("?");
  if (q === -1) return null;
  const query = raw.slice(q + 1).split("#")[0] ?? "";
  return query.length > 0 ? query : null;
}

/** Lowercase a host, drop a trailing dot, a port and a leading "www.". */
function normalizeHost(host: string): string {
  let h = host.trim().toLowerCase();
  if (h.startsWith("[")) {
    // IPv6 literal: keep the bracketed address, drop any port.
    const end = h.indexOf("]");
    h = end === -1 ? "" : h.slice(0, end + 1);
  } else {
    const colon = h.indexOf(":");
    if (colon !== -1) h = h.slice(0, colon);
  }
  if (h.endsWith(".")) h = h.slice(0, -1);
  if (h.startsWith("www.")) h = h.slice(4);
  return h;
}

/**
 * Data-minimised Referer: only the HOST of a cross-site referer.
 *
 * Returns "" when the header is absent, unparsable, not http(s), or points at
 * the request's own host (same-site navigation is not a referral). The path,
 * query, fragment, userinfo, scheme and port are never kept.
 */
export function refererHost(
  referer: string | null | undefined,
  requestHost?: string | null
): string {
  try {
    if (typeof referer !== "string" || referer.length === 0 || referer.length > 4096) {
      return "";
    }
    const url = new URL(referer.trim());
    if (url.protocol !== "http:" && url.protocol !== "https:") return "";
    const host = normalizeHost(url.hostname);
    if (!host || !/^[a-z0-9.\-[\]:]+$/.test(host)) return "";
    // x-forwarded-host may carry a proxy chain: the first entry is the client's.
    if (requestHost && normalizeHost(requestHost.split(",")[0] ?? "") === host) return "";
    return host;
  } catch {
    return "";
  }
}

/**
 * Behaviour 1: compact feature set from the inbound request. `trust` is the
 * compiled `trustedProxies`; null means the socket peer only.
 */
export function extract(
  req: IncomingRequestLike,
  h2?: H2Options,
  trust: TrustConfig | null = null
): Features {
  const get = headerGetter(req.headers);

  const ip =
    (trust
      ? resolveClientIp(req.ip, get, headerValues(req.headers, "x-forwarded-for"), trust)
      : peerClientIp(req.ip)) || null;

  const ua = get("user-agent");

  const hdr: Array<[string, string]> = [];
  for (const name of SELECTED_HEADERS) {
    const value = get(name);
    if (value !== null) hdr.push([name, value]);
  }

  const tok =
    get(TOKEN_HEADER) ?? cookieValue(get("cookie"), TOKEN_COOKIE) ?? null;

  // Only a signed request needs the host and query: the signature base covers
  // them. Everything else keeps sending the bare path (data minimisation —
  // query strings can carry personal parameters).
  const signed = get("signature-input") !== null;

  // Only present when there is one, so the feature shape is unchanged for
  // the (common) HTTP/1.1 request without a proxy fingerprint header.
  const h2fp = h2Fingerprint(req, get, h2);

  return {
    ip,
    ua,
    hdr,
    path: resolvePath(req),
    method: (req.method ?? "GET").toUpperCase(),
    tok,
    authority: signed ? (get("host") ?? get("x-forwarded-host")) : null,
    query: signed ? resolveQuery(req) : null,
    refererHost: refererHost(get("referer"), get("x-forwarded-host") ?? get("host")),
    ...(signed ? { rawPath: rawRequestPath(req) } : {}),
    ...(h2fp ? { h2: h2fp } : {}),
  };
}
