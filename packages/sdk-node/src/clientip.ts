/**
 * Client IP behind proxies (`trustedProxies`). The same semantics in every
 * Fencepost SDK, pinned by packages/testdata/client-ip.json:
 *
 * 0. Not configured (`trustedProxies` unset): the socket peer, nothing else.
 *    No header is read, so no client can choose its own address.
 * 1. A configured platform preset whose header carries one valid address
 *    wins (first configured first), but only when there is no socket peer
 *    (edge/serverless), the peer is in the platform's published ranges
 *    (PLATFORM_RANGES) or the peer is itself a trusted proxy.
 * 2. A known peer outside the trusted ranges is the client.
 * 3. Otherwise X-Forwarded-For is walked from the right; the first address
 *    outside the trusted ranges is the client. A malformed entry stops the
 *    walk at the nearest trusted hop; when every hop is trusted the leftmost
 *    entry wins. An unknown peer (no socket, e.g. Next.js middleware) counts
 *    as trusted, so the walk starts at the rightmost entry.
 */
import { parseIp } from "./cidr.js";

export const TRUST_PRESETS: Readonly<Record<string, readonly string[]>> = {
  loopback: ["127.0.0.0/8", "::1/128"],
  private: [
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "100.64.0.0/10",
    "169.254.0.0/16",
    "fc00::/7",
    "fe80::/10",
  ],
};

/** Platform presets: the header the platform sets and a client cannot. */
export const PLATFORM_HEADERS: Readonly<Record<string, string>> = {
  cloudflare: "cf-connecting-ip",
  vercel: "x-vercel-forwarded-for",
  fly: "fly-client-ip",
  netlify: "x-nf-client-connection-ip",
};

/**
 * Where each platform's header may come from (packages/testdata/
 * platform-ranges.json, how to update it: its README). Empty: the platform
 * publishes no proxy ranges, so only a missing socket or a trusted proxy
 * vouches for its header.
 */
export const PLATFORM_RANGES: Readonly<Record<string, readonly string[]>> = {
  cloudflare: [
    "173.245.48.0/20",
    "103.21.244.0/22",
    "103.22.200.0/22",
    "103.31.4.0/22",
    "141.101.64.0/18",
    "108.162.192.0/18",
    "190.93.240.0/20",
    "188.114.96.0/20",
    "197.234.240.0/22",
    "198.41.128.0/17",
    "162.158.0.0/15",
    "104.16.0.0/13",
    "104.24.0.0/14",
    "172.64.0.0/13",
    "131.0.72.0/22",
    "2400:cb00::/32",
    "2606:4700::/32",
    "2803:f800::/32",
    "2405:b500::/32",
    "2405:8100::/32",
    "2a06:98c0::/29",
    "2c0f:f248::/32",
  ],
  fly: ["172.16.0.0/12", "fdaa::/16"],
  vercel: [],
  netlify: [],
};

interface Range {
  version: 4 | 6;
  value: bigint;
  bits: number;
}

interface Platform {
  header: string;
  ranges: Range[];
}

export interface TrustConfig {
  ranges: Range[];
  /** Platform presets (header + source ranges), in configured order. */
  platforms: Platform[];
  /** Entries that are neither a preset nor a valid address/CIDR (ignored). */
  invalid: string[];
}

interface Addr {
  text: string;
  version: 4 | 6;
  value: bigint;
}

const MAPPED_DOTTED = /^::ffff:(\d{1,3}(?:\.\d{1,3}){3})$/;

function parseStrict(host: string): Addr | null {
  if (host.length === 0 || host.length > 64) return null;
  let h = host;
  if (h.includes(":")) {
    const zone = h.indexOf("%");
    if (zone !== -1) h = h.slice(0, zone);
  }
  // Octets with a leading zero are ambiguous (octal in some parsers).
  const dotted = h.slice(h.lastIndexOf(":") + 1);
  if (dotted.includes(".") && /(^|\.)0\d/.test(dotted)) return null;
  const p = parseIp(h);
  if (!p) return null;
  let text = h.toLowerCase();
  const mapped = MAPPED_DOTTED.exec(text);
  if (mapped) text = mapped[1] as string;
  if (p.version === 6 && p.value >> 32n === 0xffffn) {
    return { text, version: 4, value: p.value & 0xffffffffn };
  }
  return { text, version: p.version, value: p.value };
}

/** One address token: surrounding blanks, brackets and a port are dropped. */
export function parseAddress(raw: string | null | undefined): Addr | null {
  if (typeof raw !== "string") return null;
  let s = raw.trim();
  if (s.startsWith("[")) {
    const end = s.indexOf("]");
    if (end === -1) return null;
    const rest = s.slice(end + 1);
    if (rest !== "" && !/^:\d{1,5}$/.test(rest)) return null;
    s = s.slice(1, end);
  } else if (s.indexOf(":") !== -1 && s.indexOf(":") === s.lastIndexOf(":")) {
    // "a.b.c.d:port" (one colon is never IPv6)
    const [host, port] = s.split(":") as [string, string];
    if (!/^\d{1,5}$/.test(port)) return null;
    s = host;
  }
  return parseStrict(s);
}

function parseRange(entry: string): Range | null {
  const slash = entry.indexOf("/");
  const base = parseStrict(slash === -1 ? entry : entry.slice(0, slash));
  if (!base) return null;
  const width = base.version === 4 ? 32 : 128;
  let bits = width;
  if (slash !== -1) {
    const b = entry.slice(slash + 1);
    if (!/^\d{1,3}$/.test(b)) return null;
    bits = Number(b);
    // "::ffff:1.2.3.0/120" -> "1.2.3.0/24"
    if (base.version === 4 && entry.includes(":")) bits -= 96;
    if (bits < 0 || bits > width) return null;
  }
  return { version: base.version, value: base.value, bits };
}

/** Compile a `trustedProxies` list once; invalid entries are kept aside. */
export function compileTrustedProxies(entries: readonly unknown[]): TrustConfig {
  const out: TrustConfig = { ranges: [], platforms: [], invalid: [] };
  for (const raw of entries) {
    const entry = typeof raw === "string" ? raw.trim() : "";
    const preset = TRUST_PRESETS[entry];
    const platform = PLATFORM_HEADERS[entry];
    if (preset) {
      for (const cidr of preset) out.ranges.push(parseRange(cidr) as Range);
    } else if (platform) {
      if (!out.platforms.some((p) => p.header === platform)) {
        const ranges = (PLATFORM_RANGES[entry] ?? []).map((c) => parseRange(c) as Range);
        out.platforms.push({ header: platform, ranges });
      }
    } else {
      const range = entry ? parseRange(entry) : null;
      if (range) out.ranges.push(range);
      else out.invalid.push(String(raw));
    }
  }
  return out;
}

function trusted(addr: Addr, ranges: readonly Range[]): boolean {
  for (const r of ranges) {
    if (r.version !== addr.version) continue;
    const shift = BigInt((r.version === 4 ? 32 : 128) - r.bits);
    if (r.value >> shift === addr.value >> shift) return true;
  }
  return false;
}

/**
 * Resolve the client IP. `header(name)` returns the (comma-joined) value of a
 * header; `forwardedFor` is every X-Forwarded-For value in request order.
 * Returns "" when nothing usable is known.
 */
export function resolveClientIp(
  peer: string | null | undefined,
  header: (name: string) => string | null,
  forwardedFor: readonly string[],
  trust: TrustConfig
): string {
  const peerAddr = parseAddress(peer);
  const peerTrusted = peerAddr !== null && trusted(peerAddr, trust.ranges);
  for (const p of trust.platforms) {
    if (peerAddr && !peerTrusted && !trusted(peerAddr, p.ranges)) continue;
    const addr = parseAddress(header(p.header));
    if (addr) return addr.text;
  }
  if (peerAddr && !peerTrusted) return peerAddr.text;

  let candidate = peerAddr ? peerAddr.text : "";
  const entries = forwardedFor.join(",");
  if (entries.trim() === "") return candidate;
  const hops = entries.split(",");
  for (let i = hops.length - 1; i >= 0; i--) {
    const addr = parseAddress(hops[i]);
    if (!addr) return candidate;
    if (!trusted(addr, trust.ranges)) return addr.text;
    candidate = addr.text;
  }
  return candidate;
}

/** The client IP without `trustedProxies`: the socket peer only ("" when none). */
export function peerClientIp(peer: string | null | undefined): string {
  return parseAddress(peer)?.text ?? "";
}
