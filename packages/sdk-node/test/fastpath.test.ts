import { describe, expect, it } from "vitest";
import { fastPath } from "../src/fastpath.js";
import { TEST_POLICY, TEST_TABLES } from "./helpers.js";
import type { Features } from "../src/types.js";

function features(ua: string | null, ip: string | null): Features {
  return { ip, ua, hdr: [], path: "/", method: "GET", tok: null };
}

describe("fastpath", () => {
  it("returns a confident verdict for a UA token match with an in-range IPv4", () => {
    const r = fastPath(
      features("Mozilla/5.0 (compatible; GPTBot/1.0)", "20.15.241.7"),
      TEST_TABLES,
      TEST_POLICY
    );
    expect(r).not.toBeNull();
    expect(r?.verdict).toBe("block");
    expect(r?.family).toBe("openai:gptbot");
    expect(r?.verified).toBe(true);
  });

  it("verifies family IPs over IPv6 ranges too", () => {
    const r = fastPath(
      features("GPTBot/1.1", "2a01:4f8:1000:abcd::1"),
      TEST_TABLES,
      TEST_POLICY
    );
    expect(r?.verdict).toBe("block");
  });

  it("falls through for an impersonator (UA token match, IP outside ranges)", () => {
    const r = fastPath(
      features("Mozilla/5.0 (compatible; GPTBot/1.0)", "1.2.3.4"),
      TEST_TABLES,
      TEST_POLICY
    );
    expect(r).toBeNull();
  });

  it("matches raw tools regardless of IP", () => {
    for (const ua of [
      "python-requests/2.31",
      "curl/8.4.0",
      "Go-http-client/2.0",
      "Scrapy/2.11 (+https://scrapy.org)",
    ]) {
      const r = fastPath(features(ua, "1.2.3.4"), TEST_TABLES, TEST_POLICY);
      expect(r?.verdict, ua).toBe("block");
      expect(r?.family, ua).toBe("raw-tool");
    }
  });

  it("falls through for raw tools when policy has no raw_tools verdict", () => {
    const r = fastPath(features("curl/8.4.0", "1.2.3.4"), TEST_TABLES, {
      families: {},
    });
    expect(r).toBeNull();
  });

  it("uses the purpose verdict when the family has no explicit entry", () => {
    const r = fastPath(
      features("ClaudeBot/1.0", "160.79.104.12"),
      TEST_TABLES,
      { purposes: { training: "limit" } }
    );
    expect(r?.verdict).toBe("limit");
    expect(r?.family).toBe("anthropic:claudebot");
  });

  it("falls through when a verified family has no policy verdict at all", () => {
    const r = fastPath(
      features("GPTBot/1.0", "20.15.241.7"),
      TEST_TABLES,
      {}
    );
    expect(r).toBeNull();
  });

  it("falls through for search engines (rDNS is not a local check)", () => {
    const r = fastPath(
      features("Mozilla/5.0 (compatible; Googlebot/2.1)", "66.249.66.1"),
      TEST_TABLES,
      TEST_POLICY
    );
    expect(r).toBeNull();
  });

  it("falls through for an ordinary browser UA and for a missing UA", () => {
    expect(
      fastPath(
        features("Mozilla/5.0 (Macintosh) Safari/605.1", "1.2.3.4"),
        TEST_TABLES,
        TEST_POLICY
      )
    ).toBeNull();
    expect(fastPath(features(null, "1.2.3.4"), TEST_TABLES, TEST_POLICY)).toBeNull();
  });

  it("falls through with missing tables/policy", () => {
    expect(fastPath(features("GPTBot/1.0", "20.15.241.7"), null, null)).toBeNull();
  });
});

describe("fastpath search-engine ties", () => {
  // Bingbot is both an AI family (purpose search) and a search engine.
  const tables = {
    ...TEST_TABLES,
    families: [
      ...(TEST_TABLES.families ?? []),
      {
        id: "microsoft:bingbot",
        operator: "Microsoft",
        name: "Bingbot",
        ua_tokens: ["bingbot"],
        purpose: "search",
        verify: ["ip"],
        ip_ranges: ["198.51.100.0/24"],
      },
    ],
    search_engines: [
      ...(TEST_TABLES.search_engines ?? []),
      { id: "microsoft:bingbot", ua_tokens: ["bingbot"], rdns_suffixes: [".search.msn.com"] },
    ],
  };

  it("never decides a search engine locally, even when it is also a family", () => {
    const r = fastPath(
      features("Mozilla/5.0 (compatible; bingbot/2.0)", "198.51.100.7"),
      tables as typeof TEST_TABLES,
      TEST_POLICY
    );
    // The API resolves the tie in the search engine's favour; locally we
    // must not hand a verified search engine the AI-search action.
    expect(r).toBeNull();
  });

  it("still decides ordinary families locally", () => {
    const r = fastPath(
      features("Mozilla/5.0 (compatible; GPTBot/1.0)", "20.15.241.7"),
      tables as typeof TEST_TABLES,
      TEST_POLICY
    );
    expect(r?.family).toBe("openai:gptbot");
  });
});

describe("fastpath raw tools", () => {
  it("never reports a raw tool as verified", () => {
    // Events carry `verified`; a true here would file curl as a verified crawler.
    const r = fastPath(features("curl/8.4.0", "203.0.113.50"), TEST_TABLES, {
      ...TEST_POLICY,
      raw_tools: "block",
    });
    expect(r?.family).toBe("raw-tool");
    expect(r?.verified).toBe(false);
  });
});
