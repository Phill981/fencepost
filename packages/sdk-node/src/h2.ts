/**
 * HTTP/2 client fingerprint (Akamai format, Shuster, Black Hat EU 2017):
 *
 *   SETTINGS|WINDOW_UPDATE|PRIORITY|PSEUDO_HEADER_ORDER
 *   1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p
 *
 * Two sources, both optional, both fail open to "no fingerprint":
 *
 * 1. A fronting proxy that computes it and forwards it as a request header
 *    (default `x-h2-fingerprint`, configurable). Forwarded verbatim after a
 *    shape check; the decision API parses and normalises it.
 * 2. Native capture when the request arrived over `node:http2`: the SETTINGS
 *    the client sent (`stream.session.remoteSettings`) and the pseudo-header
 *    order (`rawHeaders`). Node does not expose WINDOW_UPDATE or PRIORITY
 *    frames, the order of SETTINGS, or whether a setting was sent with its
 *    default value, so this is a PARTIAL fingerprint: those two parts are
 *    `*` and the settings are the non-default ones, sorted by id.
 */
import type { H2Options } from "./types.js";

export const DEFAULT_H2_HEADER = "x-h2-fingerprint";
const MAX_LEN = 1024;
const SHAPE = /^[0-9a-z:;,*]*\|[0-9*]*\|[0-9:,*]*\|[masp,]+$/;

/** Headers whose presence says a proxy sits between the client and us. */
const PROXY_MARKERS = ["x-forwarded-for", "forwarded", "via", "x-real-ip"];

/** remoteSettings field → SETTINGS id, with the RFC 9113 initial value. */
const SETTINGS: ReadonlyArray<[string, number, number]> = [
  ["headerTableSize", 1, 4096],
  ["enablePush", 2, 1],
  ["maxConcurrentStreams", 3, 4294967295],
  ["initialWindowSize", 4, 65535],
  ["maxFrameSize", 5, 16384],
  ["maxHeaderListSize", 6, 4294967295],
  ["enableConnectProtocol", 8, 0],
];

const PSEUDO: Record<string, string> = {
  ":method": "m",
  ":authority": "a",
  ":scheme": "s",
  ":path": "p",
};

/** Shape check for a forwarded fingerprint; returns it normalised or null. */
export function cleanH2Header(value: string | null | undefined): string | null {
  if (typeof value !== "string") return null;
  const v = value.trim().toLowerCase().replace(/\s+/g, "");
  if (v.length === 0 || v.length > MAX_LEN || !SHAPE.test(v)) return null;
  return v;
}

function settingValue(v: unknown): number | null {
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "number" && Number.isInteger(v) && v >= 0 && v <= 4294967295) return v;
  return null;
}

function pseudoOrder(rawHeaders: unknown, headers: unknown): string[] {
  const names: string[] = [];
  if (Array.isArray(rawHeaders)) {
    // Flat [name, value, name, value, ...] as on IncomingMessage/Http2ServerRequest.
    for (let i = 0; i < rawHeaders.length; i += 2) {
      if (typeof rawHeaders[i] === "string") names.push(rawHeaders[i] as string);
    }
  } else if (headers && typeof headers === "object" && !Array.isArray(headers)) {
    // Fallback: node:http2 builds its headers object in arrival order.
    names.push(...Object.keys(headers as object));
  }
  const out: string[] = [];
  for (const n of names) {
    const letter = PSEUDO[n.toLowerCase()];
    if (letter && !out.includes(letter)) out.push(letter);
  }
  return out;
}

/**
 * Partial fingerprint of a request that came in over node:http2, or null
 * when it did not (or anything about it is unexpected).
 */
export function captureNativeH2(req: {
  stream?: unknown;
  rawHeaders?: unknown;
  headers?: unknown;
}): string | null {
  try {
    const stream = req.stream as { session?: { remoteSettings?: unknown } } | undefined;
    const rs = stream?.session?.remoteSettings as Record<string, unknown> | undefined;
    if (!rs || typeof rs !== "object") return null;
    const settings: string[] = [];
    for (const [field, id, initial] of SETTINGS) {
      const v = settingValue(rs[field]);
      if (v !== null && v !== initial) settings.push(`${id}:${v}`);
    }
    const order = pseudoOrder(req.rawHeaders, req.headers);
    if (order.length === 0) return null;
    return `${settings.join(";")}|*|*|${order.join(",")}`;
  } catch {
    return null;
  }
}

/**
 * The fingerprint to send to the decision API, or null.
 *
 * Native capture wins when it is allowed: `native: "always"`, or the default
 * `"auto"` with no proxy markers on the request. Behind a proxy the
 * connection Node sees is the proxy's, not the client's (Caddy or Envoy
 * talking HTTP/2 upstream would look like Go or nghttp2), so `"auto"` then
 * falls back to the proxy header. Directly exposed, the header is
 * client-controlled, which is another reason native capture comes first.
 */
export function h2Fingerprint(
  req: { stream?: unknown; rawHeaders?: unknown; headers?: unknown },
  get: (name: string) => string | null,
  opts: H2Options | undefined
): string | null {
  try {
    const native = opts?.native ?? "auto";
    const behindProxy = PROXY_MARKERS.some((h) => get(h) !== null);
    if (native === "always" || (native === "auto" && !behindProxy)) {
      const fp = captureNativeH2(req);
      if (fp) return fp;
    }
    const header = opts?.header === undefined ? DEFAULT_H2_HEADER : opts.header;
    if (typeof header === "string" && header.length > 0) {
      return cleanH2Header(get(header.toLowerCase()));
    }
    return null;
  } catch {
    return null;
  }
}
