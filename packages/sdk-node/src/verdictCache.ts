/**
 * Bounded LRU map with per-entry TTL. Used to cache API verdicts per client
 * (ip + ua) and route (method + normalised path).
 */
export class VerdictCache<T> {
  private readonly map = new Map<string, { value: T; expiresAt: number }>();

  constructor(private readonly maxEntries = 10_000) {}

  get(key: string, now: number = Date.now()): T | undefined {
    const entry = this.map.get(key);
    if (!entry) return undefined;
    if (entry.expiresAt <= now) {
      this.map.delete(key);
      return undefined;
    }
    // Refresh recency.
    this.map.delete(key);
    this.map.set(key, entry);
    return entry.value;
  }

  set(key: string, value: T, ttlSeconds: number, now: number = Date.now()): void {
    if (!Number.isFinite(ttlSeconds) || ttlSeconds <= 0) return;
    if (this.map.has(key)) {
      this.map.delete(key);
    } else if (this.map.size >= this.maxEntries) {
      const oldest = this.map.keys().next();
      if (!oldest.done) this.map.delete(oldest.value);
    }
    this.map.set(key, { value, expiresAt: now + ttlSeconds * 1000 });
  }

  get size(): number {
    return this.map.size;
  }

  clear(): void {
    this.map.clear();
  }
}

/**
 * The decision API's answer depends on the path (route rules and their mode,
 * honeypots, challenge and charge routes) but not on the query, so the key is
 * the client plus method and normalised path: a verdict for "/" is never
 * reused for "/blog/x", while repeat requests for one page stay cached.
 */
export function verdictCacheKey(
  ip: string | null,
  ua: string | null,
  method: string,
  path: string
): string {
  return `${ip ?? ""}\u0000${ua ?? ""}\u0000${method}\u0000${path}`;
}
