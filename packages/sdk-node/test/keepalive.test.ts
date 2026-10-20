import { describe, expect, it } from "vitest";
import { createFencepost } from "../src/core.js";
import { KeepAlive, keepAliveUnavailableReason } from "../src/keepalive.js";
import { LicenseManager } from "../src/license.js";
import { makeApi, makeJwt } from "./helpers.js";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function heartbeats(api: ReturnType<typeof makeApi>): number {
  return api.calls.filter((c) => c.url.endsWith("/v1/heartbeat")).length;
}

describe("keep-alive", () => {
  it("pings POST /v1/heartbeat with the license jwt while idle", async () => {
    const api = makeApi();
    const fp = createFencepost({ key: "sk", apiUrl: "https://api.test", fetchImpl: api.fetch, keepAliveMs: 20 });
    await sleep(90);
    const pings = api.calls.filter((c) => c.url.endsWith("/v1/heartbeat"));
    expect(pings.length).toBeGreaterThanOrEqual(2);
    expect(pings[0]!.init?.method).toBe("POST");
    expect((pings[0]!.init?.headers as Record<string, string>).authorization).toMatch(/^Bearer ey/);
    const st = fp.status().keepAlive;
    expect(st.state).toBe("on");
    expect(st.sent).toBe(pings.length);
    fp.close();
    const after = heartbeats(api);
    await sleep(60);
    expect(heartbeats(api)).toBe(after); // stopped by close()
  });

  it("skips the ping while requests already reach decide", async () => {
    const api = makeApi();
    let now = 1_000_000;
    const lastDecide = now - 1000;
    const ka = new KeepAlive({
      apiUrl: "https://api.test",
      getJwt: () => makeJwt(),
      lastContactAt: () => lastDecide,
      fetchImpl: api.fetch,
      intervalMs: 60_000,
      now: () => now,
    });
    await ka.tick();
    expect(heartbeats(api)).toBe(0);
    now += 60_000;
    await ka.tick();
    expect(heartbeats(api)).toBe(1);
  });

  it("sends nothing without a license", async () => {
    const api = makeApi();
    const ka = new KeepAlive({ apiUrl: "https://api.test", getJwt: () => null, lastContactAt: () => null, fetchImpl: api.fetch });
    await ka.tick();
    expect(api.calls.length).toBe(0);
  });

  it("fails silently: network errors, HTTP errors and a hanging PoP", async () => {
    const throwing = (async () => {
      throw new TypeError("fetch failed");
    }) as unknown as typeof fetch;
    const ka = new KeepAlive({ apiUrl: "https://api.test", getJwt: () => "jwt", lastContactAt: () => null, fetchImpl: throwing });
    await expect(ka.tick()).resolves.toBeUndefined();
    expect(ka.status().failed).toBe(1);

    const hanging = ((_: unknown, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      })) as unknown as typeof fetch;
    const slow = new KeepAlive({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      lastContactAt: () => null,
      fetchImpl: hanging,
      timeoutMs: 20,
    });
    const started = Date.now();
    await slow.tick();
    expect(Date.now() - started).toBeLessThan(500);
    expect(slow.status().lastError).toBe("heartbeat timed out");

    const notFound = (async () => new Response("", { status: 404 })) as unknown as typeof fetch;
    const old = new KeepAlive({ apiUrl: "https://api.test", getJwt: () => "jwt", lastContactAt: () => null, fetchImpl: notFound });
    await old.tick();
    expect(old.status().lastError).toBe("heartbeat returned HTTP 404");
  });

  it("is off with keepAlive: false, mode off or no key", () => {
    const api = makeApi();
    const off = createFencepost({ key: "sk", apiUrl: "https://api.test", fetchImpl: api.fetch, keepAlive: false });
    expect(off.status().keepAlive).toMatchObject({ state: "off", reason: "keepAlive: false" });
    off.close();
    expect(createFencepost({ key: "sk", mode: "off" }).status().keepAlive.state).toBe("off");
    expect(createFencepost({ key: undefined }).status().keepAlive.state).toBe("off");
  });

  it("explains where no background timer can run", () => {
    expect(keepAliveUnavailableReason({ EdgeRuntime: "edge-runtime" })).toMatch(/^edge runtime/);
    expect(keepAliveUnavailableReason({ navigator: { userAgent: "Cloudflare-Workers" } })).toMatch(/Workers/);
    expect(
      keepAliveUnavailableReason({ process: { versions: { node: "22" }, env: { AWS_LAMBDA_FUNCTION_NAME: "f" } } })
    ).toMatch(/^serverless/);
    expect(keepAliveUnavailableReason({ process: { versions: { node: "22" }, env: {} } })).toBeNull();
    expect(keepAliveUnavailableReason({})).toMatch(/long-lived/);
  });

  it("is unavailable in an edge runtime unless forced on", () => {
    const g = globalThis as { EdgeRuntime?: string };
    g.EdgeRuntime = "edge-runtime";
    try {
      const api = makeApi();
      const auto = createFencepost({ key: "sk", apiUrl: "https://api.test", fetchImpl: api.fetch });
      expect(auto.status().keepAlive.state).toBe("unavailable");
      expect(auto.status().keepAlive.reason).toMatch(/edge runtime/);
      auto.close();
      const forced = createFencepost({ key: "sk", apiUrl: "https://api.test", fetchImpl: api.fetch, keepAlive: true });
      expect(forced.status().keepAlive.state).toBe("on");
      forced.close();
    } finally {
      delete g.EdgeRuntime;
    }
  });
});

describe("license fetch budget and backoff", () => {
  it("gives up on a hanging license fetch after its timeout", async () => {
    const hanging = ((_: unknown, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      })) as unknown as typeof fetch;
    const lm = new LicenseManager({ key: "sk", apiUrl: "https://api.test", fetchImpl: hanging, fetchTimeoutMs: 30 });
    const started = Date.now();
    await lm.refresh();
    expect(Date.now() - started).toBeLessThan(500);
    expect(lm.status().lastError).toBe("license fetch timed out after 30 ms");
    lm.stop();
  });

  it("backs off: doubling from the base, capped, with ±20 % jitter", () => {
    const lm = new LicenseManager({ key: "sk", apiUrl: "https://api.test", bootstrapRetryMs: 1000, bootstrapRetryMaxMs: 8000 });
    const expected = [1000, 2000, 4000, 8000, 8000, 8000];
    expected.forEach((ms, attempt) => {
      for (let i = 0; i < 20; i++) {
        const d = lm.retryDelayMs(attempt);
        expect(d).toBeGreaterThanOrEqual(ms * 0.8);
        expect(d).toBeLessThanOrEqual(ms * 1.2);
      }
    });
    const defaults = new LicenseManager({ key: "sk", apiUrl: "https://api.test" });
    expect(defaults.retryDelayMs(0)).toBeLessThanOrEqual(6000);
    expect(defaults.retryDelayMs(20)).toBeLessThanOrEqual(360_000);
  });
});
