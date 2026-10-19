import type { Decision, DecisionContext, FencepostStatus } from "@fencepost/node";
import { RingBuffer } from "./ring";

/** One row of the console's decisions table; `decision` is the full object. */
export interface DecisionRecord {
  seq: number;
  at: number;
  requestId: string;
  path: string;
  method: string;
  ua: string | null;
  ip: string | null;
  family: string | null;
  verified: boolean | null;
  score: number | null;
  verdict: Decision["verdict"];
  source: Decision["source"];
  mode: Decision["mode"];
  enforced: boolean;
  /** HTTP status the SDK answered with, or null when the request passed through. */
  sent: number | null;
  latencyMs: number;
  decideLatencyMs: number | null;
  flagged: boolean;
  charged: boolean | null;
  challenge: boolean;
  reason: string | null;
  ttl: number | null;
  decision: Omit<Decision, "plan"> & { plan: Omit<Decision["plan"], "body"> & { bodyBytes?: number } };
}

export const RING_CAPACITY = 50;

/** What the middleware exposes to the console's route handlers. */
export interface SdkHandle {
  status(): FencepostStatus;
}

interface Registry {
  ring: RingBuffer<DecisionRecord>;
  sdk: SdkHandle | null;
  startedAt: number;
}

// The middleware (nodejs runtime) and the route handlers are separate
// bundles in the same process; globalThis is the one thing they share.
const KEY = "__fencepostTestbed";

export function registry(): Registry {
  const g = globalThis as typeof globalThis & { [KEY]?: Registry };
  if (!g[KEY]) {
    g[KEY] = { ring: new RingBuffer<DecisionRecord>(RING_CAPACITY), sdk: null, startedAt: Date.now() };
  }
  return g[KEY];
}

export function toRecord(decision: Decision, context: DecisionContext): Omit<DecisionRecord, "seq"> {
  const { plan, ...rest } = decision;
  const { body, ...planRest } = plan;
  return {
    at: Date.now(),
    requestId: decision.requestId,
    path: context.path,
    method: context.method,
    ua: context.ua,
    ip: context.ip,
    family: decision.family ?? null,
    verified: typeof decision.verified === "boolean" ? decision.verified : null,
    score: typeof decision.score === "number" ? decision.score : null,
    verdict: decision.verdict,
    source: decision.source,
    mode: decision.mode,
    enforced: decision.enforced,
    sent: plan.kind === "respond" ? (plan.status ?? 403) : null,
    latencyMs: context.latencyMs,
    decideLatencyMs: context.decideLatencyMs ?? null,
    flagged: decision.flagged === true,
    charged: typeof decision.charged === "boolean" ? decision.charged : null,
    challenge: decision.reason === "challenge",
    reason: decision.reason ?? null,
    ttl: typeof decision.ttl === "number" ? decision.ttl : null,
    decision: {
      ...rest,
      plan: body !== undefined ? { ...planRest, bodyBytes: Buffer.byteLength(body) } : planRest,
    },
  };
}

/** Record a decision in the ring (called from the middleware's onDecision). */
export function record(decision: Decision, context: DecisionContext): DecisionRecord {
  return registry().ring.push(toRecord(decision, context));
}
