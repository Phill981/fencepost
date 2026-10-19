import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { createFencepost } from "../src/core.js";
import { SDK_VERSION } from "../src/version.js";
import type { Decision, DecisionContext } from "../src/types.js";
import { hangingDecide, makeApi, makeJwt } from "./helpers.js";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function req(path: string, ua = "GPTBot/1.2", ip = "203.0.113.9") {
  return { method: "GET", path, ip, headers: { "user-agent": ua } };
}

describe("SDK_VERSION", () => {
  it("equals the package.json version", () => {
    const pkg = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
    expect(SDK_VERSION).toBe(pkg.version);
  });
});

describe("onDecision", () => {
  it("sees every decision with its request facts and latencies", async () => {
    const api = makeApi({ decide: { verdict: "block", ttl: 0, score: 90, family: "x:y" } });
    const seen: Array<[Decision, DecisionContext]> = [];
    const fp = createFencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      routes: ["/blog/:path*"],
      fetchImpl: api.fetch,
      onDecision: (d, c) => seen.push([d, c]),
    });
    await fp.handle(req("/blog/a?x=1", "Mozilla/5.0 Safari/605.1", "1.2.3.4"));
    await fp.handle(req("/pricing", "curl/8"));
    expect(seen).toHaveLength(2);
    const [api1, ctx1] = seen[0]!;
    expect(api1.source).toBe("api");
    expect(ctx1).toMatchObject({
      path: "/blog/a",
      method: "GET",
      ip: "1.2.3.4",
      ua: "Mozilla/5.0 Safari/605.1",
    });
    expect(ctx1.latencyMs).toBeGreaterThanOrEqual(0);
    expect(ctx1.decideLatencyMs).toBeGreaterThanOrEqual(0);
    const [bypass, ctx2] = seen[1]!;
    expect(bypass.source).toBe("bypass");
    expect(ctx2).toMatchObject({ path: "/pricing", ua: "curl/8", ip: "203.0.113.9" });
    expect(ctx2.decideLatencyMs).toBeUndefined();
    fp.close();
  });

  it("is called for no-key and off decisions, and its errors are swallowed", async () => {
    const sources: string[] = [];
    const noKey = createFencepost({
      key: undefined,
      onDecision: (d) => {
        sources.push(d.source);
        throw new Error("boom");
      },
    });
    const d1 = await noKey.handle(req("/x"));
    expect(d1.source).toBe("noop");
    const off = createFencepost({ key: "sk", mode: "off", onDecision: (d) => sources.push(d.source) });
    const d2 = await off.handle(req("/x"));
    expect(d2.source).toBe("off");
    expect(sources).toEqual(["noop", "off"]);
  });
});

describe("status()", () => {
  it("reports no-key and off without any network call", async () => {
    const noKey = createFencepost({ key: undefined });
    await noKey.handle(req("/x"));
    const s = noKey.status();
    expect(s.version).toBe(SDK_VERSION);
    expect(s.license.state).toBe("no-key");
    expect(s.decisions.noop).toBe(1);
    expect(s.decide.calls).toBe(0);
    const off = createFencepost({ key: "sk", mode: "off" });
    await off.handle(req("/x"));
    expect(off.status().mode).toBe("off");
    expect(off.status().license.state).toBe("off");
    expect(off.status().decisions.off).toBe(1);
  });

  it("reports a healthy license, tables, policy snapshot, decide latency and event counters", async () => {
    const api = makeApi({
      jwt: makeJwt(),
      decide: { verdict: "block", ttl: 0, score: 90, family: "openai:gptbot", verified: true },
    });
    const fp = createFencepost({
      key: "sk_test",
      apiUrl: "https://api.test/",
      site: "site_test",
      fetchImpl: api.fetch,
      flushIntervalMs: 20,
    });
    await fp.handle(req("/blog/a", "Mozilla/5.0 Safari/605.1", "1.2.3.4"));
    await fp.handle(req("/blog/b", "python-requests/2.32", "5.6.7.8"));
    await sleep(60);
    const s = fp.status();
    expect(s.apiUrl).toBe("https://api.test");
    expect(s.site).toBe("site_test");
    expect(s.license.state).toBe("ok");
    expect(s.license.claims).toEqual({});
    expect(s.license.fetchedAt).toBeTypeOf("number");
    expect(s.license.expiresAt).toBeGreaterThan(Date.now());
    expect(s.license.lastError).toBeNull();
    expect(s.tablesVersion).toBe("v2025-10-01");
    expect(s.policySnapshot).toBe(true);
    expect(s.decide.url).toBe("https://api.test/v1/decide");
    expect(s.decide.calls).toBe(1); // the raw tool took the fast path
    expect(s.decide.errors).toBe(0);
    expect(s.decide.lastLatencyMs).toBeGreaterThanOrEqual(0);
    expect(s.decide.lastOkAt).toBeTypeOf("number");
    expect(s.decisions).toMatchObject({ api: 1, fastpath: 1 });
    expect(s.events.recorded).toBe(2);
    expect(s.events.batches).toBe(1);
    expect(s.events.sent).toBe(2);
    expect(s.events.queued).toBe(0);
    expect(s.events.failed).toBe(0);
    expect(s.lastError).toBeNull();
    fp.close();
  });

  it("shows the license claims a status page may display and nothing else", async () => {
    const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
    const jwt = `${b64({ alg: "none" })}.${b64({
      sub: "x",
      site: "site_1",
      plan: "growth",
      region: "eu",
      tables: "v1",
      secret: "no",
      exp: Math.floor(Date.now() / 1000) + 3600,
    })}.sig`;
    const api = makeApi({ jwt });
    const fp = createFencepost({ key: "sk", apiUrl: "https://api.test", fetchImpl: api.fetch });
    await fp.handle(req("/a"));
    expect(fp.status().license.claims).toEqual({
      site: "site_1",
      plan: "growth",
      region: "eu",
      tables: "v1",
    });
    fp.close();
  });

  it("reports 402 as payment-required and 401 as rejected", async () => {
    const paid = createFencepost({
      key: "sk",
      apiUrl: "https://api.test",
      fetchImpl: makeApi({ licenseStatus: 402 }).fetch,
    });
    await paid.handle(req("/a"));
    expect(paid.status().license.state).toBe("payment-required");
    expect(paid.status().lastError?.where).toBe("license");
    const bad = createFencepost({
      key: "sk",
      apiUrl: "https://api.test",
      fetchImpl: makeApi({ licenseStatus: 401 }).fetch,
    });
    await bad.handle(req("/a"));
    expect(bad.status().license.state).toBe("rejected");
    expect(bad.status().license.lastError).toContain("401");
    expect(bad.status().decisions.noop).toBe(1);
  });

  it("reports an unreachable API with the network error", async () => {
    const failing = (async () => {
      throw new TypeError("fetch failed", { cause: new Error("ECONNREFUSED 127.0.0.1:1") });
    }) as unknown as typeof fetch;
    const fp = createFencepost({ key: "sk", apiUrl: "http://127.0.0.1:1", fetchImpl: failing });
    await fp.handle(req("/a"));
    const s = fp.status();
    expect(s.license.state).toBe("unreachable");
    expect(s.license.lastError).toBe("fetch failed: ECONNREFUSED 127.0.0.1:1");
    expect(s.license.lastAttemptAt).toBeTypeOf("number");
  });

  it("counts decide errors and timeouts, keeping the license ok", async () => {
    const api = makeApi({ decideStatus: 500 });
    const fp = createFencepost({ key: "sk", apiUrl: "https://api.test", fetchImpl: api.fetch });
    await fp.handle(req("/a", "Mozilla/5.0", "1.1.1.1"));
    let s = fp.status();
    expect(s.license.state).toBe("ok");
    expect(s.decide.calls).toBe(1);
    expect(s.decide.errors).toBe(1);
    expect(s.decide.timeouts).toBe(0);
    expect(s.decide.lastError).toBe("decide returned HTTP 500");
    expect(s.lastError).toMatchObject({ where: "decide" });
    expect(s.decisions.error).toBe(1);
    fp.close();

    const slow = makeApi({ decide: hangingDecide(200) });
    const fp2 = createFencepost({ key: "sk", apiUrl: "https://api.test", fetchImpl: slow.fetch });
    await fp2.handle(req("/a", "Mozilla/5.0", "1.1.1.1"));
    s = fp2.status();
    expect(s.decide.timeouts).toBe(1);
    expect(s.decide.lastError).toBe("decide timed out after 25 ms");
    fp2.close();
  });

  it("counts refused and dropped event batches", async () => {
    const api = makeApi({ decide: { verdict: "block", ttl: 0 } });
    const refusing = (async (input: string | URL | Request, init?: RequestInit) => {
      const url = String(input instanceof Request ? input.url : input);
      if (url.endsWith("/v1/events")) return new Response("", { status: 503 });
      return api.fetch(input, init);
    }) as typeof fetch;
    const fp = createFencepost({
      key: "sk",
      apiUrl: "https://api.test",
      fetchImpl: refusing,
      flushIntervalMs: 20,
    });
    await fp.handle(req("/a", "Mozilla/5.0", "1.1.1.1"));
    await sleep(60);
    const s = fp.status();
    expect(s.events.batches).toBe(1);
    expect(s.events.failed).toBe(1);
    expect(s.events.sent).toBe(0);
    expect(s.events.lastError).toBe("events batch rejected: HTTP 503");
    expect(s.lastError).toMatchObject({ where: "events" });
    fp.close();
  });
});
