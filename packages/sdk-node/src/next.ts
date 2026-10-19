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
import type { FencepostConfig, FencepostStatus } from "./types.js";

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

/** Same options as the core API; `onDecision` sees every decision with its request facts. */
export type NextFencepostConfig = FencepostConfig;

/** The middleware function, plus the instance's status and shutdown. */
export interface NextFencepostMiddleware extends NextMiddlewareLike {
  /** A snapshot of license, decide, event and decision counters. Never throws. */
  status(): FencepostStatus;
  close(): void;
}

/** Create a Next.js middleware function enforcing Fencepost verdicts. */
export function fencepost(config: NextFencepostConfig): NextFencepostMiddleware {
  const fp = createFencepost(config);

  const middleware: NextMiddlewareLike = async function fencepostMiddleware(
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

      if (decision.plan.kind === "respond") {
        return new Response(decision.plan.body ?? "", {
          status: decision.plan.status ?? 403,
          headers: decision.plan.headers,
        });
      }
      // Pass through (tarpit delay, if any, was already awaited in handle()).
      // A charged pay-per-crawl allow must still reach the crawler with
      // crawler-charged: that is NextResponse.next() with response headers,
      // i.e. a Response carrying x-middleware-next: 1 (what NextResponse.next
      // builds). Every other pass continues untouched, as before.
      const pass = decision.plan.headers;
      if (Object.keys(pass).some((name) => name.startsWith("crawler-"))) {
        return new Response(null, {
          headers: { ...pass, "x-middleware-next": "1" },
        });
      }
      return undefined;
    } catch {
      return undefined; // fail-open: never break the customer's request path
    }
  };
  return Object.assign(middleware, {
    status: () => fp.status(),
    close: () => fp.close(),
  });
}
