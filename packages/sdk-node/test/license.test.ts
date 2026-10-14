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
