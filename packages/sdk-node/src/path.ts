/**
 * Request-path normalisation, the same in every Fencepost SDK and pinned by
 * packages/testdata/paths.json. The normalised path is what the decision API
 * sees, what `routes` matches, what the verdict cache is keyed by and what
 * events report: `/%62log/x`, `//blog//x` and `/a/../blog/x` are all
 * `/blog/x`, so an encoding trick cannot dodge a route rule.
 */

/** Escapes that stay encoded: they would change the path's structure. */
const KEEP_ENCODED = new Set([0x25, 0x2f, 0x3f, 0x23]); // % / ? #

const HEX = "0123456789ABCDEF";

function hexValue(c: number): number {
  if (c >= 0x30 && c <= 0x39) return c - 0x30;
  if (c >= 0x41 && c <= 0x46) return c - 0x37;
  if (c >= 0x61 && c <= 0x66) return c - 0x57;
  return -1;
}

function pct(b: number): string {
  return `%${HEX[b >> 4]}${HEX[b & 15]}`;
}

function isControl(b: number): boolean {
  return b < 0x20 || b === 0x7f;
}

/** Length of the valid UTF-8 sequence starting at `i`, or 0. */
function utf8Length(bytes: readonly number[], i: number): number {
  const b0 = bytes[i] as number;
  let n: number;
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
    const min = k === 1 ? lo : 0x80;
    const max = k === 1 ? hi : 0xbf;
    if (b < min || b > max) return 0;
  }
  return n;
}

function decodeEscapes(raw: string): string {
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
  let out = "";
  for (let i = 0; i < bytes.length; ) {
    const b = bytes[i] as number;
    if (b < 0x80) {
      const keep = isControl(b) || (escaped[i] === true && KEEP_ENCODED.has(b));
      out += keep ? pct(b) : String.fromCharCode(b);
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
  return out;
}

function resolveDots(path: string): string {
  const segs = path.split("/");
  const stack: string[] = [];
  let trailing = false;
  for (let i = 1; i < segs.length; i++) {
    const s = segs[i] as string;
    const last = i === segs.length - 1;
    if (s === "" || s === "." || s === "..") {
      if (s === "..") stack.pop();
      if (last) trailing = true;
      continue;
    }
    stack.push(s);
  }
  if (stack.length === 0) return "/";
  return `/${stack.join("/")}${trailing ? "/" : ""}`;
}

/** The normalised form of a request path (no query). Never throws. */
export function normalizePath(raw: string | null | undefined): string {
  try {
    if (typeof raw !== "string" || raw.length === 0) return "/";
    const decoded = decodeEscapes(raw);
    return resolveDots(decoded.startsWith("/") ? decoded : `/${decoded}`);
  } catch {
    return "/";
  }
}

/**
 * The challenge page's return address: a same-origin path, else "/". A
 * leading "//" or "/\" would be another host to the browser, and it drops
 * tabs and newlines before parsing ("/\t/evil.com" is "//evil.com").
 */
export function safeReturnTo(target: string | null | undefined): string {
  if (typeof target !== "string" || !target.startsWith("/")) return "/";
  const second = target.charAt(1);
  if (second === "/" || second === "\\") return "/";
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(target)) return "/";
  return target;
}
