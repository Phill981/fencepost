/**
 * Next.js middleware wrapper.
 *
 * Typed against a minimal structural interface so `next` stays a peer/dev
 * concern only and this package compiles without it installed.
 *
 *   import { fencepost } from "@fencepost/node/next";
 *   export default fencepost({ key: process.env.FENCEPOST_KEY, mode: "monitor",
 *                              routes: ["/blog/:path*"], onError: "allow" });
 *   export const config = { matcher: ["/((?!_next|static).*)"] };
 */
import { createFencepost } from "./core.js";
import type { Decision, FencepostConfig } from "./types.js";

/** Structural subset of NextRequest that the wrapper needs. */
export interface NextRequestLike {
  url: string;
  method: string;
  headers: { get(name: string): string | null };
  nextUrl?: { pathname?: string };
  ip?: string;
}

/**
 * Returning a Response terminates the request (Next.js treats any Response
 * from middleware as the final response); returning undefined continues the
 * chain (equivalent to NextResponse.next()).
 */
export type NextMiddlewareLike = (
  request: NextRequestLike
) => Promise<Response | undefined>;

export interface NextFencepostConfig extends FencepostConfig {
  /**
   * Optional hook invoked with every decision (e.g. for logging). Errors
   * thrown here are swallowed.
   */
  onDecision?: (decision: Decision) => void;
}

/** Create a Next.js middleware function enforcing Fencepost verdicts. */
export function fencepost(config: NextFencepostConfig): NextMiddlewareLike {
  const fp = createFencepost(config);

  return async function fencepostMiddleware(
    request: NextRequestLike
  ): Promise<Response | undefined> {
    try {
      let path = request.nextUrl?.pathname;
      if (typeof path !== "string" || path.length === 0) {
        try {
          path = new URL(request.url, "http://localhost").pathname;
        } catch {
          path = "/";
        }
      }

      const decision = await fp.handle({
        ip: request.ip,
        method: request.method,
        path,
        headers: request.headers,
      });

      if (config.onDecision) {
        try {
          config.onDecision(decision);
        } catch {
          /* customer hook errors never break the request */
        }
      }

      if (decision.plan.kind === "respond") {
        return new Response(decision.plan.body ?? "", {
          status: decision.plan.status ?? 403,
          headers: decision.plan.headers,
        });
      }
      // Pass through (tarpit delay, if any, was already awaited in handle()).
      return undefined;
    } catch {
      return undefined; // fail-open: never break the customer's request path
    }
  };
}
