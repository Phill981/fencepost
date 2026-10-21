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
import { createFencepost, parseMode } from "./core.js";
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

const NO_PEER_WARNING =
  "[fencepost] Next.js middleware sees no socket address and trustedProxies is not set: " +
  "requests carry no client IP (verdicts rely on the other signals). Set trustedProxies, " +
  "e.g. [\"loopback\"] behind a reverse proxy on the same host or a platform preset such as " +
  "[\"cloudflare\"] (README \"Client IP and proxies\").";

/**
 * The platform preset for where this middleware runs, from the platform's
 * documented runtime markers: VERCEL=1 (Vercel system environment variable),
 * NETLIFY=true or the Netlify global of Netlify's edge runtime. null when
 * neither applies.
 */
export function detectPlatform(
  env: Record<string, string | undefined> | undefined = processEnv(),
  global: Record<string, unknown> = globalThis as unknown as Record<string, unknown>
): "vercel" | "netlify" | null {
  try {
    if (env?.VERCEL === "1") return "vercel";
    if (env?.NETLIFY === "true" || (typeof global.Netlify === "object" && global.Netlify !== null)) {
      return "netlify";
    }
  } catch {
    /* no environment: nothing detected */
  }
  return null;
}

function processEnv(): Record<string, string | undefined> | undefined {
  try {
    return typeof process !== "undefined" ? process.env : undefined;
  } catch {
    return undefined;
  }
}

/**
 * Create a Next.js middleware function enforcing Fencepost verdicts.
 *
 * Middleware has no socket address, so the client IP comes from headers and
 * needs `trustedProxies`. Unset, the adapter uses the detected platform
 * preset (Vercel, Netlify); elsewhere it warns once and sends no client IP
 * rather than believe a header any client can set.
 */
export function fencepost(config: NextFencepostConfig): NextFencepostMiddleware {
  let trustedProxies = config?.trustedProxies;
  if (!Array.isArray(trustedProxies)) {
    const platform = detectPlatform();
    if (platform) trustedProxies = [platform];
    else if (config?.key && parseMode(config.mode) !== "off") {
      try {
        console.warn(NO_PEER_WARNING);
      } catch {
        /* ignore */
      }
    }
  }
  const fp = createFencepost(
    trustedProxies === config?.trustedProxies ? config : { ...config, trustedProxies }
  );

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
