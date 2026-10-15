/**
 * Pay-per-crawl (beta) on the SDK side.
 *
 * The decision API answers a charge decision with additive fields: a
 * `headers` map to set on the response (`crawler-price` on a 402,
 * `crawler-charged` on a charged allow, `crawler-error` for a wrong exact
 * price), a plain-text `body` for the 402 and `charged: true` on a charged
 * allow. Those fields come from the network, so the SDK never applies them
 * blindly:
 *
 * - header names must match {@link DECIDE_HEADER_NAME_RE} (`crawler-*`, the
 *   only names the decision API documents) — Set-Cookie, Location,
 *   Content-Type, anything with CR/LF or other punctuation is dropped;
 * - header values must be at most {@link MAX_DECIDE_HEADER_VALUE} characters
 *   of printable ASCII (space and tab allowed, no CR, LF or NUL);
 * - at most {@link MAX_DECIDE_HEADERS} headers are kept;
 * - the body must be a string of at most {@link MAX_DECIDE_BODY_BYTES} bytes
 *   (UTF-8) without NUL, otherwise the SDK's default text is used.
 */

/** Request headers a paying crawler sends; forwarded verbatim in `hdr`. */
export const PRICE_REQUEST_HEADERS = ["crawler-max-price", "crawler-exact-price"] as const;

/** Allowlist for header names taken from a decide response. */
export const DECIDE_HEADER_NAME_RE = /^crawler-[a-z0-9-]{1,48}$/;
export const MAX_DECIDE_HEADERS = 8;
export const MAX_DECIDE_HEADER_VALUE = 256;
export const MAX_DECIDE_BODY_BYTES = 2048;

const SAFE_VALUE_RE = /^[\x20-\x7e\t]*$/;

/** The decide `headers` map reduced to the allowlist (lowercase names). */
export function safeDecideHeaders(raw: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  try {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) return out;
    let n = 0;
    for (const [name, value] of Object.entries(raw as Record<string, unknown>)) {
      if (n >= MAX_DECIDE_HEADERS) break;
      if (typeof name !== "string" || typeof value !== "string") continue;
      const key = name.toLowerCase();
      if (!DECIDE_HEADER_NAME_RE.test(key)) continue;
      const v = value.trim();
      if (v.length === 0 || v.length > MAX_DECIDE_HEADER_VALUE) continue;
      if (!SAFE_VALUE_RE.test(v)) continue;
      out[key] = v;
      n += 1;
    }
  } catch {
    /* never throws */
  }
  return out;
}

function utf8Length(s: string): number {
  try {
    return new TextEncoder().encode(s).length;
  } catch {
    return s.length * 3; // pessimistic
  }
}

/** The decide `body`, or null when absent, empty, too long or unsafe. */
export function safeDecideBody(raw: unknown): string | null {
  if (typeof raw !== "string" || raw.length === 0) return null;
  if (raw.includes("\u0000")) return null;
  if (utf8Length(raw) > MAX_DECIDE_BODY_BYTES) return null;
  return raw;
}

/**
 * Whether a decide response is a pay-per-crawl decision. Such a decision is
 * never cached, whatever its ttl says (decide sends ttl 0 anyway): every
 * request must be priced and ledgered.
 */
export function isChargeResponse(body: {
  charge?: unknown;
  charged?: unknown;
  headers?: unknown;
  status?: unknown;
}): boolean {
  return (
    (body.charge !== undefined && body.charge !== null) ||
    body.charged === true ||
    body.status === 402 ||
    Object.keys(safeDecideHeaders(body.headers)).length > 0
  );
}
