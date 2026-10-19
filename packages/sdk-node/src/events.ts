import { errorMessage } from "./license.js";
import type { DecisionSource, Mode, Verdict } from "./types.js";

export interface FencepostEvent {
  rid: string;
  ts: number;
  site?: string;
  ip: string | null;
  ua: string | null;
  path: string;
  method: string;
  verdict: Verdict;
  source: DecisionSource;
  mode: Mode;
  family?: string | null;
  /** Whether the operator verified the family (IP range, rDNS or WBA). */
  verified?: boolean;
  score?: number;
  flagged?: boolean;
  /**
   * Pay-per-crawl (beta): present only on charge decisions; true for a
   * charged allow. Charged allows are never sampled.
   */
  charged?: boolean;
  /** Cross-site Referer host only ("" when none); never the full URL. */
  referer_host?: string;
  /**
   * How many requests this row stands for: N for a sampled allow (1-in-N),
   * 1 for everything kept unsampled. Aggregates multiply by it. Set by
   * {@link EventReporter.record}.
   */
  sample_rate?: number;
}

/** Counters for `Fencepost.status()`; see FencepostStatus.events. */
export interface EventReporterStatus {
  queued: number;
  recorded: number;
  sent: number;
  batches: number;
  failed: number;
  dropped: number;
  lastFlushAt: number | null;
  lastError: string | null;
  lastErrorAt: number | null;
}

export interface EventReporterOptions {
  apiUrl: string;
  getJwt: () => string | null;
  fetchImpl?: typeof fetch;
  /** Flush interval in ms. Default 5000. */
  flushIntervalMs?: number;
  /** Flush when this many events are queued. Default 50. */
  maxBatch?: number;
  /** Sample rate for allow events (1-in-N). Default 10. */
  sampleAllow?: number;
}

/**
 * Behaviour 5: sampled, batched, fire-and-forget event reporting.
 * Never throws, never blocks the request path, best-effort only.
 */
export class EventReporter {
  private queue: FencepostEvent[] = [];
  private allowCounter = 0;
  private timer: ReturnType<typeof setInterval> | undefined;
  private closed = false;
  private recorded = 0;
  private sent = 0;
  private batches = 0;
  private failed = 0;
  private dropped = 0;
  private lastFlushAt: number | null = null;
  private lastError: string | null = null;
  private lastErrorAt: number | null = null;

  constructor(private readonly opts: EventReporterOptions) {
    try {
      this.timer = setInterval(() => this.flush(), opts.flushIntervalMs ?? 5000);
      (this.timer as unknown as { unref?: () => void }).unref?.();
    } catch {
      this.timer = undefined; // no timers in this runtime: flush on batch size only
    }
  }

  /** Queue an event. Allows are sampled 1-in-10; every non-allow is kept. */
  record(event: FencepostEvent): void {
    try {
      if (this.closed) return;
      let sampleRate = 1;
      if (event.verdict === "allow" && !event.flagged && event.charged !== true) {
        this.allowCounter += 1;
        const n = Math.max(1, Math.floor(this.opts.sampleAllow ?? 10));
        if (this.allowCounter % n !== 1 && n !== 1) return;
        sampleRate = n;
      }
      this.queue.push({ ...event, sample_rate: sampleRate });
      this.recorded += 1;
      if (this.queue.length >= (this.opts.maxBatch ?? 50)) this.flush();
    } catch {
      /* never throws */
    }
  }

  /** Fire-and-forget POST /v1/events. Errors are swallowed. */
  flush(): void {
    try {
      if (this.queue.length === 0) return;
      const batch = this.queue;
      this.queue = [];
      const jwt = this.opts.getJwt();
      if (!jwt) {
        this.dropped += batch.length; // no license: drop silently
        return;
      }
      const f = this.opts.fetchImpl ?? fetch;
      this.batches += 1;
      this.lastFlushAt = Date.now();
      void Promise.resolve(
        f(`${this.opts.apiUrl}/v1/events`, {
          method: "POST",
          headers: {
            authorization: `Bearer ${jwt}`,
            "content-type": "application/json",
          },
          body: JSON.stringify({ events: batch }),
          keepalive: true,
        })
      )
        .then((res) => {
          if (res.ok) this.sent += batch.length;
          else this.noteFailure(`events batch rejected: HTTP ${res.status}`);
        })
        .catch((err: unknown) => {
          this.noteFailure(`events batch failed: ${errorMessage(err)}`);
        });
    } catch {
      /* never throws */
    }
  }

  /** Never throws. */
  status(): EventReporterStatus {
    return {
      queued: this.queue.length,
      recorded: this.recorded,
      sent: this.sent,
      batches: this.batches,
      failed: this.failed,
      dropped: this.dropped,
      lastFlushAt: this.lastFlushAt,
      lastError: this.lastError,
      lastErrorAt: this.lastErrorAt,
    };
  }

  close(): void {
    try {
      this.closed = true;
      if (this.timer !== undefined) clearInterval(this.timer);
      this.flush();
    } catch {
      /* never throws */
    }
  }

  private noteFailure(message: string): void {
    this.failed += 1;
    this.lastError = message;
    this.lastErrorAt = Date.now();
  }
}
