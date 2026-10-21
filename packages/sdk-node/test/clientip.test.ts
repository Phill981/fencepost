import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  PLATFORM_HEADERS,
  PLATFORM_RANGES,
  TRUST_PRESETS,
  compileTrustedProxies,
} from "../src/clientip.js";
import { createFencepost } from "../src/core.js";
import { extract } from "../src/extract.js";

interface Vector {
  name: string;
  trustedProxies: string[] | null;
  peer: string;
  headers: Array<[string, string]>;
  want: string | null;
  warns: boolean;
}

const vectors = JSON.parse(
  readFileSync(new URL("../../testdata/client-ip.json", import.meta.url), "utf8")
) as {
  presets: Record<string, string[]>;
  platforms: Record<string, string>;
  cases: Vector[];
};

describe("client IP vectors (packages/testdata/client-ip.json)", () => {
  afterEach(() => vi.restoreAllMocks());

  it("presets and platform headers match the shared table", () => {
    expect(TRUST_PRESETS).toEqual(vectors.presets);
    expect(PLATFORM_HEADERS).toEqual(vectors.platforms);
  });

  it("platform ranges match packages/testdata/platform-ranges.json", () => {
    const shared = JSON.parse(
      readFileSync(new URL("../../testdata/platform-ranges.json", import.meta.url), "utf8")
    ) as { platforms: Record<string, { header: string; ranges: string[] }> };
    const ranges: Record<string, string[]> = {};
    for (const [name, p] of Object.entries(shared.platforms)) {
      ranges[name] = p.ranges;
      expect(PLATFORM_HEADERS[name]).toBe(p.header);
    }
    expect(PLATFORM_RANGES).toEqual(ranges);
    // Every range compiles (an invalid one would silently trust nothing).
    for (const name of Object.keys(ranges)) {
      expect(compileTrustedProxies(ranges[name] as string[]).invalid).toEqual([]);
    }
  });

  for (const v of vectors.cases.filter((c) => c.trustedProxies !== null)) {
    it(v.name, () => {
      const trust = compileTrustedProxies(v.trustedProxies as string[]);
      // Array headers, plain-object headers and fetch Headers must agree.
      const asRecord: Record<string, string[]> = {};
      const asHeaders = new Headers();
      for (const [name, value] of v.headers) {
        (asRecord[name] ??= []).push(value);
        asHeaders.append(name, value);
      }
      for (const headers of [v.headers, asRecord, asHeaders]) {
        const f = extract({ ip: v.peer, method: "GET", path: "/", headers }, undefined, trust);
        expect(f.ip ?? "").toBe(v.want);
      }
    });
  }

  for (const v of vectors.cases.filter((c) => c.trustedProxies === null)) {
    it(`${v.name} (address)`, () => {
      const f = extract({ ip: v.peer, method: "GET", path: "/", headers: v.headers }, undefined, null);
      expect(f.ip ?? "").toBe(v.want);
    });
    it(v.name, async () => {
      const spy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
      const fp = createFencepost({ key: undefined });
      const req = { ip: v.peer, method: "GET", path: "/", headers: v.headers };
      await fp.handle(req);
      await fp.handle(req);
      const hits = spy.mock.calls.filter((c) => String(c[0]).includes("X-Forwarded-For"));
      expect(hits.length).toBe(v.warns ? 1 : 0);
      fp.close();
    });
  }

  it("configured trust never warns, invalid entries warn once at start", async () => {
    const spy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const fp = createFencepost({ key: undefined, trustedProxies: ["loopback", "nope"] });
    await fp.handle({ method: "GET", path: "/", headers: { "x-forwarded-for": "203.0.113.7" } });
    const msgs = spy.mock.calls.map((c) => String(c[0]));
    expect(msgs.some((m) => m.includes("X-Forwarded-For"))).toBe(false);
    expect(msgs.filter((m) => m.includes('"nope"')).length).toBe(1);
    fp.close();
  });
});
