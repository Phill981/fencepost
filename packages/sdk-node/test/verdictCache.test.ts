import { describe, expect, it } from "vitest";
import { VerdictCache, verdictCacheKey } from "../src/verdictCache.js";

describe("verdictCache", () => {
  it("returns a value before its TTL and expires it after", () => {
    const cache = new VerdictCache<string>();
    cache.set("k", "v", 10, 1_000); // ttl 10s at t=1000ms
    expect(cache.get("k", 5_000)).toBe("v");
    expect(cache.get("k", 10_999)).toBe("v");
    expect(cache.get("k", 11_000)).toBeUndefined();
    expect(cache.size).toBe(0); // expired entry pruned
  });

  it("ignores non-positive TTLs", () => {
    const cache = new VerdictCache<string>();
    cache.set("k", "v", 0);
    cache.set("k2", "v", -5);
    expect(cache.size).toBe(0);
  });

  it("evicts the least recently used entry at capacity", () => {
    const cache = new VerdictCache<number>(3);
    cache.set("a", 1, 100, 0);
    cache.set("b", 2, 100, 0);
    cache.set("c", 3, 100, 0);
    cache.get("a", 1); // refresh "a" -> "b" is now oldest
    cache.set("d", 4, 100, 1);
    expect(cache.size).toBe(3);
    expect(cache.get("b", 2)).toBeUndefined();
    expect(cache.get("a", 2)).toBe(1);
    expect(cache.get("d", 2)).toBe(4);
  });

  it("builds distinct keys per ip+ua", () => {
    expect(verdictCacheKey("1.1.1.1", "ua")).not.toBe(
      verdictCacheKey("1.1.1.2", "ua")
    );
    expect(verdictCacheKey("1.1.1.1", "ua-a")).not.toBe(
      verdictCacheKey("1.1.1.1", "ua-b")
    );
    expect(verdictCacheKey(null, null)).toBe("\u0000");
  });
});
