import { describe, expect, it } from "vitest";
import {
  analyticsSnippet,
  classifyTraffic,
  TRAFFIC_HEADER,
} from "../src/analytics.js";
import { createFencepost } from "../src/core.js";
import type { DecideResponse, FencepostConfig } from "../src/types.js";
import { makeApi } from "./helpers.js";

function instance(decide: DecideResponse | undefined, config: Partial<FencepostConfig> = {}) {
  const api = makeApi(decide ? { decide } : { decideStatus: 503 });
  const fp = createFencepost({
    key: "sk_test",
    apiUrl: "https://api.test",
    mode: "monitor",
    fetchImpl: api.fetch,
    ...config,
  });
  return fp;
}

const browser = {
  ip: "198.51.100.10",
  method: "GET",
  path: "/blog/post",
  headers: { "user-agent": "Mozilla/5.0 (Macintosh) Safari/605.1", accept: "text/html" },
};

const human: DecideResponse = { verdict: "allow", score: 5, family: null, ttl: 0 };
const headless: DecideResponse = {
  verdict: "block",
  score: 85,
  family: "headless:chrome",
  ttl: 0,
  mode: "monitor",
};

describe("classifyTraffic", () => {
  it("mirrors the dashboard rule: family or high score is automated", () => {
    expect(classifyTraffic({ source: "api", family: null, score: 5 })).toBe("human");
    expect(classifyTraffic({ source: "api", family: "unknown", score: 19 })).toBe("human");
    expect(classifyTraffic({ source: "api", family: null, score: 20 })).toBe("automated");
    expect(classifyTraffic({ source: "fastpath", family: "google:googlebot" })).toBe("automated");
    expect(classifyTraffic({ source: "cache", family: "openai:gptbot", score: 0 })).toBe(
      "automated"
    );
  });

  it("never claims anything without evidence", () => {
    for (const source of ["error", "bypass", "noop", "off"] as const) {
      expect(classifyTraffic({ source, family: null, score: 1 })).toBeUndefined();
    }
    expect(classifyTraffic({ source: "api", family: null })).toBeUndefined();
  });
});

describe("exposeTrafficClass", () => {
  it("is off by default: no class, no header", async () => {
    const fp = instance(human);
    const d = await fp.handle(browser);
    expect(d.trafficClass).toBeUndefined();
    expect(d.plan.headers[TRAFFIC_HEADER]).toBeUndefined();
    expect(analyticsSnippet(d)).toBe("");
    fp.close();
  });

  it("flags humans and automation on pass plans, and nothing else", async () => {
    let fp = instance(human, { exposeTrafficClass: true });
    let d = await fp.handle(browser);
    expect(d.trafficClass).toBe("human");
    expect(d.plan.headers[TRAFFIC_HEADER]).toBe("human");
    fp.close();

    // Monitor mode lets the headless browser through: that is the page load
    // the analytics tag would otherwise count as a person.
    fp = instance(headless, { exposeTrafficClass: true });
    d = await fp.handle(browser);
    expect(d.plan.kind).toBe("pass");
    expect(d.trafficClass).toBe("automated");
    expect(d.plan.headers[TRAFFIC_HEADER]).toBe("automated");
    // Only the coarse flag: the header value never carries family or score.
    expect(Object.values(d.plan.headers).join(" ")).not.toContain("headless");
    fp.close();
  });

  it("leaves enforced responses and fail-open decisions unflagged", async () => {
    let fp = instance({ ...headless, mode: "enforce" }, { exposeTrafficClass: true });
    let d = await fp.handle(browser);
    expect(d.plan.kind).toBe("respond");
    expect(d.trafficClass).toBeUndefined();
    fp.close();

    fp = instance(undefined, { exposeTrafficClass: true }); // decide 503 → fail open
    d = await fp.handle(browser);
    expect(d.source).toBe("error");
    expect(d.trafficClass).toBeUndefined();
    expect(d.plan.headers[TRAFFIC_HEADER]).toBeUndefined();
    fp.close();
  });

  it("does not change what is reported in events", async () => {
    const api = makeApi({ decide: headless });
    const fp = createFencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
      exposeTrafficClass: true,
      flushIntervalMs: 10,
    });
    await fp.handle(browser);
    await new Promise((r) => setTimeout(r, 50));
    expect(JSON.stringify(api.eventBodies())).not.toContain("trafficClass");
    fp.close();
  });
});

describe("analyticsSnippet", () => {
  it("renders only the coarse flag, with an optional nonce and global", () => {
    expect(analyticsSnippet({ trafficClass: "automated" })).toBe(
      '<script>window.fencepostTraffic="automated";</script>'
    );
    expect(
      analyticsSnippet({ trafficClass: "human" }, { nonce: "abc123+/=", globalName: "fpT" })
    ).toBe('<script nonce="abc123+/=">window.fpT="human";</script>');
  });

  it("refuses unsafe names, nonces and values", () => {
    expect(analyticsSnippet({ trafficClass: "human" }, { globalName: "a;alert(1)" })).toBe("");
    expect(analyticsSnippet({ trafficClass: "human" }, { nonce: '"><x' })).toBe(
      '<script>window.fencepostTraffic="human";</script>'
    );
    expect(
      analyticsSnippet({ trafficClass: "</script>" as unknown as "human" })
    ).toBe("");
    expect(analyticsSnippet({})).toBe("");
  });
});
