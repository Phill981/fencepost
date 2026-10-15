/**
 * Bot-free analytics, client side (opt-in, OFF by default).
 *
 * With `exposeTrafficClass: true` every passed-through decision that the SDK
 * actually classified carries a coarse `trafficClass` ("human" or
 * "automated") and the response header `x-fencepost-traffic`. Server-rendered
 * pages can then print `analyticsSnippet(decision)` before the GA4 /
 * Plausible tag so the tag can label (or skip) automated page loads.
 *
 * Only the coarse flag is ever exposed: never the score, the family, the
 * verdict reason or the request id. Decisions the SDK did not classify
 * (bypassed routes, no key, API unreachable, kill switch) carry no flag, so
 * a page never claims "human" without evidence.
 */
import type { Decision, DecisionSource, TrafficClass } from "./types.js";

/** Response header carrying the coarse class (only when the option is on). */
export const TRAFFIC_HEADER = "x-fencepost-traffic";

/** Default global the snippet assigns (`window.fencepostTraffic`). */
export const DEFAULT_TRAFFIC_GLOBAL = "fencepostTraffic";

/**
 * Same threshold as the control plane's classification (HUMAN_SCORE_MAX):
 * no family and a score below it is a human.
 */
export const HUMAN_SCORE_MAX = 20;

const CLASSIFIED_SOURCES: ReadonlySet<DecisionSource> = new Set([
  "fastpath",
  "cache",
  "api",
]);

/**
 * The coarse class of a decision, or undefined when the SDK has no basis
 * for one. Mirrors the dashboard: any family (verified crawler, raw tool,
 * spoofer) or a high score is automated.
 */
export function classifyTraffic(
  d: Pick<Decision, "source" | "family" | "score">
): TrafficClass | undefined {
  if (!CLASSIFIED_SOURCES.has(d.source)) return undefined;
  const family = (d.family ?? "").trim().toLowerCase();
  if (family && family !== "unknown" && family !== "-" && family !== "none") {
    return "automated";
  }
  if (typeof d.score !== "number" || !Number.isFinite(d.score)) return undefined;
  return d.score < HUMAN_SCORE_MAX ? "human" : "automated";
}

/** Attach the class to a pass decision (mutates; respond plans are left alone). */
export function applyTrafficClass(decision: Decision): Decision {
  if (decision.plan.kind !== "pass") return decision;
  const cls = classifyTraffic(decision);
  if (!cls) return decision;
  decision.trafficClass = cls;
  decision.plan.headers[TRAFFIC_HEADER] = cls;
  return decision;
}

export interface SnippetOptions {
  /** CSP nonce for the inline script (base64 / url-safe characters only). */
  nonce?: string;
  /** Global to assign; must be a plain JS identifier. */
  globalName?: string;
}

const IDENT_RE = /^[A-Za-z_$][A-Za-z0-9_$]{0,63}$/;
const NONCE_RE = /^[A-Za-z0-9+/=_-]{1,128}$/;

/**
 * An inline `<script>` that sets `window.<globalName>` to "human" or
 * "automated". Returns "" when the decision carries no class (option off,
 * or nothing to go on), so it is always safe to print.
 */
export function analyticsSnippet(
  decision: Pick<Decision, "trafficClass">,
  options: SnippetOptions = {}
): string {
  const cls = decision.trafficClass;
  if (cls !== "human" && cls !== "automated") return "";
  const name = options.globalName ?? DEFAULT_TRAFFIC_GLOBAL;
  if (!IDENT_RE.test(name)) return "";
  const nonce =
    options.nonce !== undefined && NONCE_RE.test(options.nonce)
      ? ` nonce="${options.nonce}"`
      : "";
  return `<script${nonce}>window.${name}="${cls}";</script>`;
}
