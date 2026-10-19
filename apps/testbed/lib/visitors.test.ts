import { describe, expect, it } from "vitest";
import {
  CHROME_UA,
  GO_H2_FINGERPRINT,
  GPTBOT_UA,
  IPS,
  PROFILES,
  findProfile,
  humanSession,
  profileForIp,
  roundtripRequests,
} from "./visitors";

describe("simulated visitors", () => {
  it("every profile has a unique id and a unique spoofed address", () => {
    expect(new Set(PROFILES.map((p) => p.id)).size).toBe(PROFILES.length);
    expect(new Set(PROFILES.map((p) => p.ip)).size).toBe(PROFILES.length);
    for (const p of PROFILES) {
      expect(p.requests.length, p.id).toBeGreaterThan(0);
      for (const r of p.requests) {
        expect(r.headers["x-forwarded-for"], `${p.id} ${r.path}`).toBe(p.ip);
        expect(r.headers["user-agent"], `${p.id} ${r.path}`).toBeTruthy();
        expect(r.path.startsWith("/")).toBe(true);
      }
    }
  });

  it("covers every path the detection cares about", () => {
    const ids = PROFILES.map((p) => p.id);
    for (const id of [
      "human",
      "gptbot",
      "claudebot",
      "googlebot",
      "gptbot-spoofed",
      "python-requests",
      "scrapy",
      "headless",
      "burst",
      "honeypot",
      "asset-starved",
      "paycrawl",
    ]) {
      expect(ids).toContain(id);
    }
  });

  it("verified crawlers use the lab fixture ranges, the impersonator does not", () => {
    expect(findProfile("gptbot")!.ip.startsWith("203.0.113.")).toBe(true);
    expect(Number(findProfile("gptbot")!.ip.split(".")[3])).toBeLessThan(64);
    const claude = Number(findProfile("claudebot")!.ip.split(".")[3]);
    expect(claude).toBeGreaterThanOrEqual(64);
    expect(claude).toBeLessThan(128);
    expect(findProfile("googlebot")!.ip.startsWith("198.51.100.")).toBe(true);
    expect(findProfile("gptbot-spoofed")!.ip.startsWith("203.0.113.")).toBe(false);
    expect(findProfile("gptbot-spoofed")!.requests[0]!.headers["user-agent"]).toBe(GPTBOT_UA);
  });

  it("a human session is the page plus three assets with browser headers", () => {
    const s = humanSession("192.0.2.1");
    expect(s.map((r) => r.path)).toEqual([
      "/blog/hello-world",
      "/assets/site.css",
      "/assets/logo.svg",
      "/assets/app.js",
    ]);
    expect(s[0]!.headers["sec-fetch-dest"]).toBe("document");
    expect(s[0]!.headers["accept"]).toContain("text/html");
    expect(s[0]!.headers["accept-language"]).toBeTruthy();
    expect(s[1]!.headers["sec-fetch-dest"]).toBe("style");
    expect(s[1]!.headers["referer"]).toContain("/blog/hello-world");
    expect(s[2]!.headers["sec-fetch-dest"]).toBe("image");
    expect(s[3]!.headers["sec-fetch-dest"]).toBe("script");
    for (const r of s) expect(r.headers["user-agent"]).toBe(CHROME_UA);
  });

  it("the headless profile is a browser UA with bare headers and a library h2 fingerprint", () => {
    const r = findProfile("headless")!.requests[0]!;
    expect(r.headers["user-agent"]).toBe(CHROME_UA);
    expect(r.headers["accept-language"]).toBeUndefined();
    expect(r.headers["referer"]).toBeUndefined();
    expect(r.headers["accept"]).toContain("text/html");
    expect(r.headers["x-h2-fingerprint"]).toBe(GO_H2_FINGERPRINT);
  });

  it("raw tools name themselves and never send browser headers", () => {
    for (const id of ["python-requests", "scrapy"]) {
      const r = findProfile(id)!.requests[0]!;
      expect(r.headers["user-agent"]).toMatch(/python-requests|Scrapy/);
      expect(r.headers["sec-fetch-dest"]).toBeUndefined();
    }
  });

  it("the burst is 50 requests from one address, the starved crawl 12 pages and no assets", () => {
    const burst = findProfile("burst")!;
    expect(burst.requests).toHaveLength(50);
    expect(new Set(burst.requests.map((r) => r.headers["x-forwarded-for"])).size).toBe(1);
    // Every request must reach the decision API: distinct ip+ua cache keys.
    expect(new Set(burst.requests.map((r) => r.headers["user-agent"])).size).toBe(50);
    expect(burst.requests.every((r) => r.headers["user-agent"]!.startsWith(CHROME_UA))).toBe(true);
    const honeypot = findProfile("honeypot")!;
    expect(honeypot.requests[0]!.headers["user-agent"]).not.toBe(honeypot.requests[1]!.headers["user-agent"]);
    const starved = findProfile("asset-starved")!;
    expect(starved.requests).toHaveLength(12);
    expect(starved.requests.every((r) => r.path.startsWith("/products/"))).toBe(true);
    expect(starved.requests.some((r) => r.path.startsWith("/assets/"))).toBe(false);
    expect(new Set(starved.requests.map((r) => r.headers["user-agent"])).size).toBe(12);
  });

  it("the honeypot profile hits /wp-login.php first, then a normal page from the same address", () => {
    const h = findProfile("honeypot")!;
    expect(h.requests.map((r) => r.path)).toEqual(["/wp-login.php", "/blog/second-post"]);
  });

  it("the paying crawler declares a price on the first request only", () => {
    const p = findProfile("paycrawl")!;
    expect(p.requests[0]!.headers["crawler-max-price"]).toBe("USD 0.01");
    expect(p.requests[1]!.headers["crawler-max-price"]).toBeUndefined();
    expect(p.ip.startsWith("203.0.113.")).toBe(true);
  });

  it("maps a decision's address back to its profile; the round-trip address maps to none", () => {
    expect(profileForIp(IPS.gptbot)?.id).toBe("gptbot");
    expect(profileForIp("10.0.0.1")).toBeUndefined();
    expect(profileForIp(null)).toBeUndefined();
    const rt = roundtripRequests("abc", 3);
    expect(rt).toHaveLength(3);
    expect(rt.every((r) => r.path === "/blog/roundtrip-abc")).toBe(true);
    expect(profileForIp(rt[0]!.headers["x-forwarded-for"])).toBeUndefined();
  });
});
