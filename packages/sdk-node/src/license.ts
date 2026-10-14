import type { PolicySnapshot, Tables } from "./types.js";

const SIX_HOURS_MS = 6 * 60 * 60 * 1000;
const JWT_FALLBACK_TTL_MS = 24 * 60 * 60 * 1000;
const WARN_INTERVAL_MS = 60 * 60 * 1000;

interface LicenseState {
  jwt: string;
  tables: Tables | null;
  policy: PolicySnapshot | null;
  fetchedAt: number;
  jwtExpiresAt: number;
}

export interface LicenseManagerOptions {
  key: string;
  apiUrl: string;
  fetchImpl?: typeof fetch;
  cachePath?: string;
  refreshIntervalMs?: number;
  now?: () => number;
  warn?: (msg: string) => void;
}

function decodeJwtExpiry(jwt: string): number | null {
  try {
    const payload = jwt.split(".")[1];
    if (!payload) return null;
    const json = JSON.parse(
      atob(payload.replace(/-/g, "+").replace(/_/g, "/"))
    ) as { exp?: unknown };
    return typeof json.exp === "number" ? json.exp * 1000 : null;
  } catch {
    return null;
  }
}

/**
 * Behaviour 6: license + tables lifecycle.
 * - GET /v1/license with the secret key on boot and every 6 h.
 * - 402 => the SDK becomes a no-op (fail-open), warning once per hour.
 * - API unreachable => keep the cached jwt+tables until jwt expiry (24 h
 *   fallback when the jwt has no exp claim), then no-op.
 */
export class LicenseManager {
  private state: LicenseState | null = null;
  private paymentRequired = false;
  private lastWarnAt = -Infinity;
  private timer: ReturnType<typeof setInterval> | undefined;
  private initPromise: Promise<void> | null = null;

  constructor(private readonly opts: LicenseManagerOptions) {}

  start(): Promise<void> {
    this.initPromise = this.refresh();
    try {
      this.timer = setInterval(
        () => void this.refresh(),
        this.opts.refreshIntervalMs ?? SIX_HOURS_MS
      );
      (this.timer as unknown as { unref?: () => void }).unref?.();
    } catch {
      this.timer = undefined;
    }
    return this.initPromise;
  }

  /** Resolves when the boot license fetch has settled (never rejects). */
  whenReady(): Promise<void> {
    return this.initPromise ?? Promise.resolve();
  }

  async refresh(): Promise<void> {
    try {
      const f = this.opts.fetchImpl ?? fetch;
      const res = await f(`${this.opts.apiUrl}/v1/license`, {
        method: "GET",
        headers: { authorization: `Bearer ${this.opts.key}` },
      });
      if (res.status === 402) {
        this.paymentRequired = true;
        this.warnThrottled(
          "license check returned 402 (payment required); SDK is now a no-op (fail-open)"
        );
        return;
      }
      if (!res.ok) throw new Error(`license fetch failed: ${res.status}`);
      const body = (await res.json()) as {
        jwt?: unknown;
        tables?: Tables | string | null;
        policy?: PolicySnapshot | null;
      };
      if (typeof body.jwt !== "string" || body.jwt.length === 0) {
        throw new Error("license response missing jwt");
      }
      this.paymentRequired = false;

      let tables: Tables | null = null;
      if (typeof body.tables === "string") {
        tables = await this.fetchTables(body.tables, f, body.jwt);
      } else if (body.tables && typeof body.tables === "object") {
        tables = body.tables;
      }

      const now = this.now();
      this.state = {
        jwt: body.jwt,
        tables: tables ?? this.state?.tables ?? null,
        policy: body.policy ?? null,
        fetchedAt: now,
        jwtExpiresAt: decodeJwtExpiry(body.jwt) ?? now + JWT_FALLBACK_TTL_MS,
      };
      void this.persist();
    } catch {
      // Unreachable or malformed: keep whatever we have; try disk as a last resort.
      if (!this.state) await this.loadFromDisk();
    }
  }

  private async fetchTables(
    version: string,
    f: typeof fetch,
    jwt: string
  ): Promise<Tables | null> {
    try {
      const res = await f(
        `${this.opts.apiUrl}/v1/tables/${encodeURIComponent(version)}`,
        { method: "GET", headers: { authorization: `Bearer ${jwt}` } }
      );
      if (!res.ok) return null;
      const body = (await res.json()) as Tables;
      return body && typeof body === "object" ? body : null;
    } catch {
      return null;
    }
  }

  /** Current jwt, or null when the SDK must no-op (402, expired, never loaded). */
  getJwt(): string | null {
    if (this.paymentRequired) {
      this.warnThrottled(
        "license is 402 (payment required); requests pass through unfiltered"
      );
      return null;
    }
    if (!this.state) return null;
    if (this.now() >= this.state.jwtExpiresAt) {
      this.warnThrottled(
        "cached license jwt expired and the API is unreachable; requests pass through unfiltered"
      );
      return null;
    }
    return this.state.jwt;
  }

  getTables(): Tables | null {
    return this.state?.tables ?? null;
  }

  getPolicy(): PolicySnapshot | null {
    return this.state?.policy ?? null;
  }

  stop(): void {
    if (this.timer !== undefined) clearInterval(this.timer);
    this.timer = undefined;
  }

  private now(): number {
    return (this.opts.now ?? Date.now)();
  }

  private warnThrottled(msg: string): void {
    const now = this.now();
    if (now - this.lastWarnAt < WARN_INTERVAL_MS) return;
    this.lastWarnAt = now;
    try {
      (this.opts.warn ?? ((m: string) => console.warn(m)))(`[fencepost] ${msg}`);
    } catch {
      /* never throws */
    }
  }

  private async persist(): Promise<void> {
    if (!this.opts.cachePath || !this.state) return;
    try {
      const fs = await import("node:fs/promises");
      await fs.writeFile(this.opts.cachePath, JSON.stringify(this.state), "utf8");
    } catch {
      /* disk cache is best effort */
    }
  }

  private async loadFromDisk(): Promise<void> {
    if (!this.opts.cachePath) return;
    try {
      const fs = await import("node:fs/promises");
      const raw = await fs.readFile(this.opts.cachePath, "utf8");
      const parsed = JSON.parse(raw) as LicenseState;
      if (
        parsed &&
        typeof parsed.jwt === "string" &&
        typeof parsed.jwtExpiresAt === "number"
      ) {
        this.state = parsed;
      }
    } catch {
      /* disk cache is best effort */
    }
  }
}
