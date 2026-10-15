import { ipInRanges } from "./cidr.js";
import type {
  Features,
  PolicySnapshot,
  Tables,
  Verdict,
} from "./types.js";

/**
 * Raw automation tools that identify themselves honestly. A match here is
 * confident without IP verification.
 */
const RAW_TOOL_RE =
  /\b(python-requests|python-urllib|curl|libcurl|wget|go-http-client|scrapy|aiohttp|httpie)\b/i;

export interface FastPathResult {
  verdict: Verdict;
  family: string | null;
  verified: boolean;
  reason: string;
}

function familyVerdict(
  policy: PolicySnapshot | null | undefined,
  familyId: string,
  purpose: string | undefined
): Verdict | undefined {
  if (!policy) return undefined;
  return (
    policy.families?.[familyId] ??
    (purpose ? policy.purposes?.[purpose] : undefined) ??
    policy.default_family
  );
}

/**
 * Behaviour 2: fast path. Returns a confident local verdict, or null to fall
 * through to the decide API. Confident means:
 *   - UA token match AND source IP inside the family's published ranges, or
 *   - a raw-tool UA (curl, python-requests, Go-http-client, Scrapy, ...).
 * A UA token match with an IP outside the published ranges is an impersonator
 * candidate and always falls through. Search-engine entries verify via rDNS,
 * which is not a local check, so they fall through too.
 */
export function fastPath(
  features: Features,
  tables: Tables | null | undefined,
  policy: PolicySnapshot | null | undefined
): FastPathResult | null {
  try {
    const ua = features.ua;
    if (!ua) return null;

    if (RAW_TOOL_RE.test(ua)) {
      const verdict = policy?.raw_tools;
      if (verdict) {
        return {
          verdict,
          family: "raw-tool",
          // A raw tool names itself honestly but no operator vouches for it:
          // reporting it as verified would file curl as a verified crawler.
          verified: false,
          reason: "fastpath:raw-tool",
        };
      }
      return null; // no local policy for raw tools -> ask the API
    }

    const uaLower = ua.toLowerCase();

    // A UA that names a search engine is never decided locally. Some operators
    // are listed both as an AI family and as a search engine (Bingbot,
    // Applebot); the API resolves that tie in the search engine's favour, and
    // a local family verdict here would rate-limit a verified search engine.
    const namesSearchEngine = (tables?.search_engines ?? []).some((engine) =>
      (engine.ua_tokens ?? []).some(
        (t) => t.length > 0 && uaLower.includes(t.toLowerCase())
      )
    );
    if (namesSearchEngine) return null;

    for (const family of tables?.families ?? []) {
      const tokens = family.ua_tokens;
      if (!tokens || tokens.length === 0) continue;
      const tokenMatch = tokens.some(
        (t) => t.length > 0 && uaLower.includes(t.toLowerCase())
      );
      if (!tokenMatch) continue;

      const verifiesByIp = !family.verify || family.verify.includes("ip");
      if (
        verifiesByIp &&
        family.ip_ranges &&
        family.ip_ranges.length > 0 &&
        ipInRanges(features.ip, family.ip_ranges)
      ) {
        const verdict = familyVerdict(policy, family.id, family.purpose);
        if (verdict) {
          return {
            verdict,
            family: family.id,
            verified: true,
            reason: `fastpath:${family.id}`,
          };
        }
      }
      // Token matched but not verifiable/verified locally (possible
      // impersonator, missing ranges, or no policy entry): fall through.
      return null;
    }

    // Search engines verify via rDNS; not a local check. Fall through.
    return null;
  } catch {
    return null; // when in doubt, the API decides
  }
}
