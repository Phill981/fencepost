/**
 * Small self-contained CIDR matcher for IPv4 and IPv6.
 * No dependencies; addresses are compared as bigints.
 */

export interface ParsedIp {
  version: 4 | 6;
  value: bigint;
}

const V4_PART = /^\d{1,3}$/;
const V6_GROUP = /^[0-9a-fA-F]{1,4}$/;

export function parseIp(raw: string): ParsedIp | null {
  if (typeof raw !== "string" || raw.length === 0 || raw.length > 64) return null;
  let ip = raw.trim();
  // Strip IPv6 zone index ("fe80::1%eth0").
  const zone = ip.indexOf("%");
  if (zone !== -1) ip = ip.slice(0, zone);
  if (ip.includes(":")) return parseIpv6(ip);
  return parseIpv4(ip);
}

function parseIpv4(ip: string): ParsedIp | null {
  const parts = ip.split(".");
  if (parts.length !== 4) return null;
  let value = 0n;
  for (const part of parts) {
    if (!V4_PART.test(part)) return null;
    const n = Number(part);
    if (n > 255) return null;
    value = (value << 8n) | BigInt(n);
  }
  return { version: 4, value };
}

function parseIpv6(input: string): ParsedIp | null {
  let ip = input;
  // Embedded IPv4 tail ("::ffff:192.0.2.1") -> two hextets.
  if (ip.includes(".")) {
    const i = ip.lastIndexOf(":");
    if (i === -1) return null;
    const v4 = parseIpv4(ip.slice(i + 1));
    if (!v4) return null;
    const n = Number(v4.value);
    ip =
      ip.slice(0, i + 1) +
      (((n >>> 16) & 0xffff).toString(16) + ":" + (n & 0xffff).toString(16));
  }
  const halves = ip.split("::");
  if (halves.length > 2) return null;
  const left = halves[0] ? halves[0].split(":") : [];
  const right =
    halves.length === 2 ? (halves[1] ? halves[1].split(":") : []) : null;

  let groups: string[];
  if (right === null) {
    groups = left;
    if (groups.length !== 8) return null;
  } else {
    const fill = 8 - left.length - right.length;
    if (fill < 1) return null;
    groups = [...left, ...new Array<string>(fill).fill("0"), ...right];
  }

  let value = 0n;
  for (const g of groups) {
    if (!V6_GROUP.test(g)) return null;
    value = (value << 16n) | BigInt(parseInt(g, 16));
  }
  return { version: 6, value };
}

/** True when `ip` falls inside `cidr` ("20.15.240.0/20", "2a01:4f8::/32", or a bare IP). */
export function cidrContains(cidr: string, ip: string): boolean {
  try {
    if (typeof cidr !== "string") return false;
    const slash = cidr.indexOf("/");
    const base = parseIp(slash === -1 ? cidr : cidr.slice(0, slash));
    const target = parseIp(ip);
    if (!base || !target || base.version !== target.version) return false;
    const bits = base.version === 4 ? 32 : 128;
    let prefix = bits;
    if (slash !== -1) {
      const p = cidr.slice(slash + 1);
      if (!/^\d{1,3}$/.test(p)) return false;
      prefix = Number(p);
      if (prefix < 0 || prefix > bits) return false;
    }
    const shift = BigInt(bits - prefix);
    return base.value >> shift === target.value >> shift;
  } catch {
    return false;
  }
}

/** True when `ip` matches any CIDR in `ranges`. */
export function ipInRanges(
  ip: string | null | undefined,
  ranges: readonly string[] | undefined
): boolean {
  if (!ip || !ranges || ranges.length === 0) return false;
  for (const range of ranges) {
    if (cidrContains(range, ip)) return true;
  }
  return false;
}
