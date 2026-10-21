import { describe, expect, it, vi } from "vitest";
import { LicenseManager } from "../src/license.js";
import { makeApi, makeJwt, TEST_TABLES } from "./helpers.js";

describe("license", () => {
  it("fetches jwt, tables, and policy on refresh", async () => {
    const api = makeApi();
    const lm = new LicenseManager({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
    });
    await lm.refresh();
    expect(lm.getJwt()).toBeTruthy();
    expect(lm.getTables()?.version).toBe(TEST_TABLES.version);
    expect(lm.getPolicy()?.raw_tools).toBe("block");
    expect(api.licenseCalls()).toBe(1);
  });

  it("fetches GET /v1/tables/{version} when the license carries a version string", async () => {
    const api = makeApi({ tables: "v2025-10-01" });
    const lm = new LicenseManager({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
    });
    await lm.refresh();
    expect(api.tablesCalls()).toBe(1);
    expect(api.calls.some((c) => c.url.includes("/v1/tables/v2025-10-01"))).toBe(
      true
    );
    expect(lm.getTables()?.families?.length).toBeGreaterThan(0);
  });

  it("402 turns the SDK into a no-op and warns at most once per hour", async () => {
    const warn = vi.fn();
    const api = makeApi({ licenseStatus: 402 });
    let now = 1_000_000;
    const lm = new LicenseManager({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
      now: () => now,
      warn,
    });
    await lm.refresh();
    expect(lm.getJwt()).toBeNull();
    expect(lm.getJwt()).toBeNull();
    expect(warn).toHaveBeenCalledTimes(1);
    now += 3_600_001; // an hour later it may warn again
    expect(lm.getJwt()).toBeNull();
    expect(warn).toHaveBeenCalledTimes(2);
  });

  it("keeps the cached jwt when the API becomes unreachable", async () => {
    const api = makeApi();
    let fail = false;
    const flaky = (async (input: string | URL | Request, init?: RequestInit) => {
      if (fail) throw new Error("unreachable");
      return api.fetch(input, init);
    }) as typeof fetch;
    const lm = new LicenseManager({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: flaky,
    });
    await lm.refresh();
    const jwt = lm.getJwt();
    expect(jwt).toBeTruthy();
    fail = true;
    await lm.refresh();
    expect(lm.getJwt()).toBe(jwt); // still serving the cached license
  });

  it("no-ops once the cached jwt expires", async () => {
    const warn = vi.fn();
    let now = Date.now();
    const api = makeApi({ jwt: makeJwt(3600) }); // expires in 1 h
    const lm = new LicenseManager({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
      now: () => now,
      warn,
    });
    await lm.refresh();
    expect(lm.getJwt()).toBeTruthy();
    now += 3_600_000 + 1_000; // past expiry
    expect(lm.getJwt()).toBeNull();
    expect(warn).toHaveBeenCalled();
  });

  it("falls back to a 24 h expiry when the jwt has no exp claim", async () => {
    let now = 1_700_000_000_000;
    const api = makeApi({ jwt: "not-a-real.jwt" });
    const lm = new LicenseManager({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
      now: () => now,
    });
    await lm.refresh();
    expect(lm.getJwt()).toBe("not-a-real.jwt");
    now += 24 * 3_600_000 - 1;
    expect(lm.getJwt()).toBe("not-a-real.jwt");
    now += 2;
    expect(lm.getJwt()).toBeNull();
  });

  it("sends the secret key as a bearer token on /v1/license", async () => {
    const api = makeApi();
    const lm = new LicenseManager({
      key: "sk_secret",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
    });
    await lm.refresh();
    const call = api.calls.find((c) => c.url.includes("/v1/license"));
    expect(
      (call?.init?.headers as Record<string, string>).authorization
    ).toBe("Bearer sk_secret");
  });
});

describe("license bootstrap retry", () => {
  it("retries soon while no license was ever obtained, then settles into the normal interval", async () => {
    let calls = 0;
    const flaky = (async () => {
      calls += 1;
      if (calls < 3) throw new TypeError("fetch failed");
      return new Response(JSON.stringify({ jwt: makeJwt(), tables: null }), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }) as unknown as typeof fetch;
    const lm = new LicenseManager({
      key: "sk",
      apiUrl: "https://api.test",
      fetchImpl: flaky,
      refreshIntervalMs: 60_000,
      bootstrapRetryMs: 15,
    });
    await lm.start();
    expect(lm.getJwt()).toBeNull();
    expect(lm.status().state).toBe("unreachable");
    await new Promise((r) => setTimeout(r, 80));
    expect(calls).toBe(3);
    expect(lm.getJwt()).not.toBeNull();
    expect(lm.status().state).toBe("ok");
    await new Promise((r) => setTimeout(r, 40));
    expect(calls).toBe(3); // no more bootstrap retries once licensed
    lm.stop();
  });

  it("does not retry after stop() or on a 402", async () => {
    let calls = 0;
    const failing = (async () => {
      calls += 1;
      throw new TypeError("fetch failed");
    }) as unknown as typeof fetch;
    const lm = new LicenseManager({ key: "sk", apiUrl: "https://api.test", fetchImpl: failing, bootstrapRetryMs: 10 });
    await lm.start();
    lm.stop();
    await new Promise((r) => setTimeout(r, 40));
    expect(calls).toBe(1);

    let paid = 0;
    const payment = (async () => {
      paid += 1;
      return new Response("", { status: 402 });
    }) as unknown as typeof fetch;
    const lm2 = new LicenseManager({ key: "sk", apiUrl: "https://api.test", fetchImpl: payment, bootstrapRetryMs: 10, warn: () => {} });
    await lm2.start();
    await new Promise((r) => setTimeout(r, 40));
    expect(paid).toBe(1);
    lm2.stop();
  });
});

describe("license disk cache", () => {
  it("is written owner-only (0600) through a rename, also over a world-readable file", async () => {
    const { mkdtemp, readdir, readFile, stat, writeFile } = await import("node:fs/promises");
    const { tmpdir } = await import("node:os");
    const { join } = await import("node:path");
    const dir = await mkdtemp(join(tmpdir(), "fp-license-"));
    const cachePath = join(dir, "license.json");
    await writeFile(cachePath, "{}", { mode: 0o644 });
    const api = makeApi();
    const lm = new LicenseManager({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
      cachePath,
    });
    await lm.refresh();
    await vi.waitFor(async () => {
      expect(JSON.parse(await readFile(cachePath, "utf8")).jwt).toBeTruthy();
    });
    expect((await stat(cachePath)).mode & 0o777).toBe(0o600);
    expect(await readdir(dir)).toEqual(["license.json"]);
  });
});
