import type { LicenseState, PolicySnapshot, Tables } from "./types.js";

const SIX_HOURS_MS = 6 * 60 * 60 * 1000;
/**
 * While there is no license at all (boot fetch failed, nothing on disk), a
 * 6 h wait would leave the SDK a no-op for 6 h after a start-up race with
 * the API; retry sooner until the first license arrives: 5 s, doubling, at
 * most 5 min apart, each wait ±20 % (the same schedule in every SDK).
 */
export const BOOTSTRAP_RETRY_MS = 5 * 1000;
export const BOOTSTRAP_RETRY_MAX_MS = 5 * 60 * 1000;
/** Budget of one license fetch, tables included (the same as Go, Ruby and PHP). */
export const LICENSE_FETCH_TIMEOUT_MS = 10 * 1000;
const JWT_FALLBACK_TTL_MS = 24 * 60 * 60 * 1000;
const WARN_INTERVAL_MS = 60 * 60 * 1000;

interface CachedLicense {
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
  /** First retry delay while no license has been obtained yet (default 5 s, doubling up to 5 min). */
  bootstrapRetryMs?: number;
  /** Cap of the bootstrap retry delay (default 5 min). */
  bootstrapRetryMaxMs?: number;
  /** Budget of one license + tables fetch (default 10 s). */
  fetchTimeoutMs?: number;
  now?: () => number;
  warn?: (msg: string) => void;
}

function decodeJwtPayload(jwt: string): Record<string, unknown> | null {
  try {
    const payload = jwt.split(".")[1];
    if (!payload) return null;
    const json = JSON.parse(
      atob(payload.replace(/-/g, "+").replace(/_/g, "/"))
    ) as unknown;
    return json && typeof json === "object" ? (json as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function decodeJwtExpiry(jwt: string): number | null {
  const exp = decodeJwtPayload(jwt)?.exp;
  return typeof exp === "number" ? exp * 1000 : null;
}

/** The claims a status page may show. Never the signature or anything else. */
const SHOWN_CLAIMS = ["site", "plan", "region", "tables"] as const;

function shownClaims(jwt: string): Record<string, string> | null {
  const payload = decodeJwtPayload(jwt);
  if (!payload) return null;
  const out: Record<string, string> = {};
  for (const name of SHOWN_CLAIMS) {
    const v = payload[name];
    if (typeof v === "string") out[name] = v;
  }
  return out;
}

/** What the SDK knows about its license, for `Fencepost.status()`. */
export interface LicenseStatus {
  state: LicenseState;
  claims: Record<string, string> | null;
  fetchedAt: number | null;
  expiresAt: number | null;
  lastAttemptAt: number | null;
  lastError: string | null;
  lastErrorAt: number | null;
}

export function errorMessage(err: unknown): string {
  if (err instanceof Error) {
    // Node's fetch wraps the socket error in a TypeError("fetch failed").
    const cause = (err as { cause?: unknown }).cause;
    const inner = cause instanceof Error ? `: ${cause.message}` : "";
    return `${err.message}${inner}`;
  }
  return String(err);
}

/**
 * Behaviour 6: license + tables lifecycle.
 * - GET /v1/license with the secret key on boot and every 6 h; one fetch
 *   (tables included) gets 10 s. Without any license yet, retried after 5 s,
 *   doubling up to 5 min.
 * - 402 => the SDK becomes a no-op (fail-open), warning once per hour.
 * - API unreachable => keep the cached jwt+tables until jwt expiry (24 h
 *   fallback when the jwt has no exp claim), then no-op.
 */
export class LicenseManager {
  private state: CachedLicense | null = null;
  private paymentRequired = false;
  private lastWarnAt = -Infinity;
  private timer: ReturnType<typeof setInterval> | undefined;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private retryAttempt = 0;
  private stopped = false;
  private initPromise: Promise<void> | null = null;
  private lastAttemptAt: number | null = null;
  private lastError: string | null = null;
  private lastErrorAt: number | null = null;
  private lastHttpStatus: number | null = null;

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
    this.lastAttemptAt = this.now();
    this.lastHttpStatus = null;
    const budget = this.opts.fetchTimeoutMs ?? LICENSE_FETCH_TIMEOUT_MS;
    const controller = new AbortController();
    const deadline = setTimeout(() => controller.abort(), budget);
    (deadline as unknown as { unref?: () => void }).unref?.();
    try {
      const f = this.opts.fetchImpl ?? fetch;
      const res = await f(`${this.opts.apiUrl}/v1/license`, {
        method: "GET",
        signal: controller.signal,
        headers: { authorization: `Bearer ${this.opts.key}` },
      });
      this.lastHttpStatus = res.status;
      if (res.status === 402) {
        this.paymentRequired = true;
        this.noteError("license fetch returned 402 (payment required)");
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
      this.lastError = null;

      let tables: Tables | null = null;
      if (typeof body.tables === "string") {
        tables = await this.fetchTables(body.tables, f, body.jwt, controller.signal);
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
      this.retryAttempt = 0;
      void this.persist();
    } catch (err) {
      // Unreachable or malformed: keep whatever we have; try disk as a last resort.
      this.noteError(
        controller.signal.aborted ? `license fetch timed out after ${budget} ms` : errorMessage(err)
      );
      if (!this.state) await this.loadFromDisk();
      if (!this.state) this.scheduleBootstrapRetry();
    } finally {
      clearTimeout(deadline);
    }
  }

  /** Delay before bootstrap retry number `attempt` (0-based): capped doubling, ±20 % jitter. */
  retryDelayMs(attempt: number): number {
    const base = this.opts.bootstrapRetryMs ?? BOOTSTRAP_RETRY_MS;
    const cap = Math.max(base, this.opts.bootstrapRetryMaxMs ?? BOOTSTRAP_RETRY_MAX_MS);
    const delay = Math.min(cap, base * 2 ** Math.min(attempt, 30));
    return delay * (0.8 + Math.random() * 0.4);
  }

  private scheduleBootstrapRetry(): void {
    if (this.stopped || this.retryTimer !== undefined) return;
    try {
      const delay = this.retryDelayMs(this.retryAttempt);
      this.retryAttempt += 1;
      this.retryTimer = setTimeout(() => {
        this.retryTimer = undefined;
        if (!this.stopped && !this.state && !this.paymentRequired) void this.refresh();
      }, delay);
      (this.retryTimer as unknown as { unref?: () => void }).unref?.();
    } catch {
      this.retryTimer = undefined;
    }
  }

  /** Never throws; `state` is what `getJwt()` would act on right now. */
  status(): LicenseStatus {
    const base = {
      claims: this.state ? shownClaims(this.state.jwt) : null,
      fetchedAt: this.state?.fetchedAt ?? null,
      expiresAt: this.state?.jwtExpiresAt ?? null,
      lastAttemptAt: this.lastAttemptAt,
      lastError: this.lastError,
      lastErrorAt: this.lastErrorAt,
    };
    let state: LicenseState;
    if (this.paymentRequired) state = "payment-required";
    else if (!this.state) {
      if (this.lastAttemptAt === null || this.lastError === null) state = "loading";
      else if (this.lastHttpStatus !== null && this.lastHttpStatus >= 400 && this.lastHttpStatus < 500) {
        state = "rejected";
      } else state = "unreachable";
    } else if (this.now() >= this.state.jwtExpiresAt) state = "expired";
    else state = "ok";
    return { state, ...base };
  }

  private noteError(message: string): void {
    this.lastError = message;
    this.lastErrorAt = this.now();
  }

  private async fetchTables(
    version: string,
    f: typeof fetch,
    jwt: string,
    signal: AbortSignal
  ): Promise<Tables | null> {
    try {
      const res = await f(
        `${this.opts.apiUrl}/v1/tables/${encodeURIComponent(version)}`,
        { method: "GET", signal, headers: { authorization: `Bearer ${jwt}` } }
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
    this.stopped = true;
    if (this.timer !== undefined) clearInterval(this.timer);
    this.timer = undefined;
    if (this.retryTimer !== undefined) clearTimeout(this.retryTimer);
    this.retryTimer = undefined;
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

  /**
   * The cache holds the license JWT, a bearer credential: owner-only (0600),
   * written to a temp file and renamed so a reader never sees half a file and
   * a cache that was world-readable is replaced, not rewritten in place.
   */
  private async persist(): Promise<void> {
    if (!this.opts.cachePath || !this.state) return;
    const target = this.opts.cachePath;
    const tmp = `${target}.${Date.now()}.${Math.random().toString(36).slice(2)}.tmp`;
    try {
      const fs = await import("node:fs/promises");
      try {
        await fs.writeFile(tmp, JSON.stringify(this.state), { encoding: "utf8", mode: 0o600 });
        await fs.rename(tmp, target);
      } catch {
        await fs.unlink(tmp).catch(() => undefined);
      }
    } catch {
      /* disk cache is best effort */
    }
  }

  private async loadFromDisk(): Promise<void> {
    if (!this.opts.cachePath) return;
    try {
      const fs = await import("node:fs/promises");
      const raw = await fs.readFile(this.opts.cachePath, "utf8");
      const parsed = JSON.parse(raw) as CachedLicense;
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
