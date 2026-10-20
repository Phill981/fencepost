import { errorMessage } from "./license.js";

/** How often an idle SDK tells decide it is still installed. */
export const KEEPALIVE_INTERVAL_MS = 5 * 60 * 1000;
/** Budget of one keep-alive call; it runs in the background, never on a request. */
export const KEEPALIVE_TIMEOUT_MS = 5000;
/** Each wait is the interval ±10 %, so a fleet started together does not ping in step. */
const JITTER = 0.1;

export type KeepAliveState = "on" | "off" | "unavailable";

export interface KeepAliveStatus {
  state: KeepAliveState;
  /** Why the keep-alive is off or unavailable; null while it is on. */
  reason: string | null;
  intervalMs: number;
  sent: number;
  failed: number;
  lastSentAt: number | null;
  lastOkAt: number | null;
  lastError: string | null;
}

export interface KeepAliveOptions {
  apiUrl: string;
  getJwt: () => string | null;
  /** Last time anything authenticated reached decide (a decide call, an event batch). */
  lastContactAt: () => number | null;
  fetchImpl?: typeof fetch;
  intervalMs?: number;
  timeoutMs?: number;
  now?: () => number;
}

interface RuntimeGlobals {
  EdgeRuntime?: unknown;
  navigator?: { userAgent?: unknown };
  process?: { versions?: { node?: unknown }; env?: Record<string, string | undefined> };
}

/**
 * Where a background timer cannot run between requests. Edge runtimes and
 * Workers freeze or drop the isolate between requests, and a serverless
 * function is frozen between invocations: a timer there either never fires
 * or fires only while a request is already reporting.
 */
export function keepAliveUnavailableReason(
  g: RuntimeGlobals = globalThis as RuntimeGlobals
): string | null {
  try {
    if (typeof g.EdgeRuntime !== "undefined") {
      return "edge runtime: no background timers between requests; the site reports while it serves traffic";
    }
    if (g.navigator?.userAgent === "Cloudflare-Workers") {
      return "Cloudflare Workers: no background timers between requests; the site reports while it serves traffic";
    }
    const env = g.process?.env;
    if (env?.AWS_LAMBDA_FUNCTION_NAME || env?.FUNCTION_TARGET) {
      return "serverless function: frozen between invocations; the site reports while it serves traffic";
    }
    if (typeof g.process?.versions?.node !== "string") {
      return "not a long-lived Node.js process; the site reports while it serves traffic";
    }
    return null;
  } catch {
    return "runtime could not be detected";
  }
}

/**
 * Keep-alive. Without traffic the SDK makes no authenticated
 * call, so the dashboard would show an installed but idle site as stale.
 * About every 5 minutes, and only when nothing else reached decide in that
 * time, POST /v1/heartbeat with the license JWT. Unref'd timer (never keeps
 * the process alive), never throws, never touches the request path.
 */
export class KeepAlive {
  private timer: ReturnType<typeof setTimeout> | undefined;
  private stopped = false;
  private inFlight = false;
  private readonly intervalMs: number;
  private sent = 0;
  private failed = 0;
  private lastSentAt: number | null = null;
  private lastOkAt: number | null = null;
  private lastError: string | null = null;

  constructor(private readonly opts: KeepAliveOptions) {
    this.intervalMs = Math.max(1, opts.intervalMs ?? KEEPALIVE_INTERVAL_MS);
  }

  start(): void {
    this.schedule();
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== undefined) clearTimeout(this.timer);
    this.timer = undefined;
  }

  /** One keep-alive, if due. Exposed for tests; never rejects. */
  async tick(): Promise<void> {
    if (this.stopped || this.inFlight) return;
    try {
      const jwt = this.opts.getJwt();
      if (!jwt) return; // no license yet (or 402): the license retry handles that
      const last = this.opts.lastContactAt();
      if (last !== null && this.now() - last < this.intervalMs * (1 - JITTER)) return;
      this.inFlight = true;
      this.lastSentAt = this.now();
      this.sent += 1;
      const controller = new AbortController();
      const t = setTimeout(() => controller.abort(), this.opts.timeoutMs ?? KEEPALIVE_TIMEOUT_MS);
      (t as unknown as { unref?: () => void }).unref?.();
      try {
        const f = this.opts.fetchImpl ?? fetch;
        const res = await f(`${this.opts.apiUrl}/v1/heartbeat`, {
          method: "POST",
          signal: controller.signal,
          headers: { authorization: `Bearer ${jwt}` },
        });
        try {
          await res.body?.cancel();
        } catch {
          /* nothing to drain */
        }
        if (res.ok) {
          this.lastOkAt = this.now();
          this.lastError = null;
        } else this.noteFailure(`heartbeat returned HTTP ${res.status}`);
      } catch (err) {
        this.noteFailure(controller.signal.aborted ? "heartbeat timed out" : errorMessage(err));
      } finally {
        clearTimeout(t);
      }
    } catch {
      /* never throws */
    } finally {
      this.inFlight = false;
    }
  }

  status(): Omit<KeepAliveStatus, "state" | "reason"> {
    return {
      intervalMs: this.intervalMs,
      sent: this.sent,
      failed: this.failed,
      lastSentAt: this.lastSentAt,
      lastOkAt: this.lastOkAt,
      lastError: this.lastError,
    };
  }

  private schedule(): void {
    if (this.stopped) return;
    try {
      const delay = this.intervalMs * (1 - JITTER + Math.random() * 2 * JITTER);
      this.timer = setTimeout(() => {
        this.timer = undefined;
        void this.tick().finally(() => this.schedule());
      }, delay);
      (this.timer as unknown as { unref?: () => void }).unref?.();
    } catch {
      this.timer = undefined; // no timers in this runtime
    }
  }

  private noteFailure(message: string): void {
    this.failed += 1;
    this.lastError = message;
  }

  private now(): number {
    return (this.opts.now ?? Date.now)();
  }
}
