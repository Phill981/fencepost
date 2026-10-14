import type { Features, HeadersInput, IncomingRequestLike } from "./types.js";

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

export function resolvePath(req: IncomingRequestLike): string {
  if (typeof req.path === "string" && req.path.length > 0) {
    // Strip query string if one slipped in.
    const q = req.path.indexOf("?");
    return q === -1 ? req.path : req.path.slice(0, q);
  }
  if (typeof req.url === "string" && req.url.length > 0) {
    try {
      return new URL(req.url, "http://localhost").pathname;
    } catch {
      /* fall through */
    }
  }
  return "/";
}

/** Behaviour 1: compact feature set from the inbound request. */
export function extract(req: IncomingRequestLike): Features {
  const get = headerGetter(req.headers);

  // IP: socket/platform-provided first, else leftmost x-forwarded-for.
  let ip: string | null = null;
  if (typeof req.ip === "string" && req.ip.trim().length > 0) {
    ip = req.ip.trim();
  } else {
    const xff = get("x-forwarded-for");
    if (xff) {
      const leftmost = xff.split(",")[0]?.trim();
      if (leftmost) ip = leftmost;
    }
  }

  const ua = get("user-agent");

  const hdr: Array<[string, string]> = [];
  for (const name of SELECTED_HEADERS) {
    const value = get(name);
    if (value !== null) hdr.push([name, value]);
  }

  const tok =
    get(TOKEN_HEADER) ?? cookieValue(get("cookie"), TOKEN_COOKIE) ?? null;

  return {
    ip,
    ua,
    hdr,
    path: resolvePath(req),
    method: (req.method ?? "GET").toUpperCase(),
    tok,
  };
}
