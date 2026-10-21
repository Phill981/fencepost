/** The five verdicts a Fencepost decision can carry. */
export type Verdict = "allow" | "limit" | "cache" | "tarpit" | "block";

/**
 * The `mode` config value. "monitor" and "enforce" are only the default for
 * decisions that carry no mode of their own (fast-path, fail-open); a mode
 * returned by the decision API always wins. "off" is a local kill switch:
 * the SDK does nothing at all and every request passes through untouched.
 */
export type Mode = "monitor" | "enforce" | "off";

/** The mode a decision was made under: what the decision API or the local default said. */
export type DecisionMode = "monitor" | "enforce";

export type OnError = "allow" | "allow-flagged";

/** One entry in the operator tables published by the Fencepost API. */
export interface TableFamily {
  id: string;
  operator?: string;
  name?: string;
  ua_tokens?: string[];
  purpose?: string;
  verify?: string[];
  ip_ranges?: string[];
  doc_url?: string;
}

export interface SearchEngine {
  id: string;
  ua_tokens?: string[];
  rdns_suffixes?: string[];
}

/** Table document served by GET /v1/tables/{version} (or inline in the license). */
export interface Tables {
  version: string;
  families?: TableFamily[];
  search_engines?: SearchEngine[];
}

/**
 * Local policy snapshot included in the license response. Fast-path verdicts
 * come from here; when a match has no policy entry we fall through to the API.
 */
export interface PolicySnapshot {
  /** Verdict per family id, e.g. { "openai:gptbot": "block" }. */
  families?: Record<string, Verdict>;
  /** Verdict per purpose, e.g. { "training": "block" }. */
  purposes?: Record<string, Verdict>;
  /** Verdict for raw-tool user agents (curl, python-requests, ...). */
  raw_tools?: Verdict;
  /** Fallback verdict for a verified family with no explicit entry. */
  default_family?: Verdict;
  /** HTTP status to use for block responses (default 403). */
  block_status?: number;
}

/** Body returned by POST /v1/decide. */
export interface DecideResponse {
  verdict: Verdict;
  score?: number;
  family?: string | null;
  verified?: boolean;
  ttl?: number;
  reason?: string;
  status?: number;
  /** The route rule's (or site default's) mode. When present, the SDK follows it. */
  mode?: DecisionMode;
  /** Opt-in client challenge: the server wants a proof of work. */
  challenge_required?: boolean;
  challenge?: string;
  challenge_difficulty?: number;
  /**
   * Pay-per-crawl (beta): response headers to set (`crawler-price`,
   * `crawler-charged`, `crawler-error`). Only `crawler-*` names with safe
   * values are applied, see the README.
   */
  headers?: Record<string, string>;
  /** Pay-per-crawl (beta): plain-text body for a 402. */
  body?: string;
  /** Pay-per-crawl (beta): true on a charged allow. */
  charged?: boolean;
  /** Pay-per-crawl (beta): outcome details (not used by the SDK). */
  charge?: {
    outcome?: string;
    price_usd?: number;
    currency?: string;
    offer_usd?: number;
    beta?: boolean;
  };
}

/** Compact feature set extracted from an inbound request. */
export interface Features {
  ip: string | null;
  ua: string | null;
  /** Selected headers, in canonical order, as [name, value] pairs. */
  hdr: Array<[string, string]>;
  /** The normalised path (packages/testdata/paths.json), no query. */
  path: string;
  /** The path exactly as received — set only for Web Bot Auth signed requests. */
  rawPath?: string | null;
  method: string;
  /** Fencepost token (header or cookie), if present. */
  tok: string | null;
  /** Host the request was sent to — set only for Web Bot Auth signed requests. */
  authority?: string | null;
  /** Query string without "?" — set only for Web Bot Auth signed requests. */
  query?: string | null;
  /**
   * Host of a cross-site Referer (lowercased, no scheme/port/path/query,
   * leading "www." stripped); "" when absent, same-site or malformed. Only
   * this host is ever reported in events — never the Referer URL.
   */
  refererHost?: string;
  /**
   * HTTP/2 client fingerprint (Akamai format) from the proxy header or the
   * node:http2 capture; null when neither is available. Partial captures
   * carry `*` for the parts Node cannot see.
   */
  h2?: string | null;
}

/** Where a decision came from. */
export type DecisionSource =
  | "fastpath"
  | "cache"
  | "api"
  | "error"
  | "noop"
  | "bypass"
  | "off";

/**
 * What the caller should do with the response. `kind: "pass"` means forward
 * the request (optionally attaching `headers` to the response); `kind:
 * "respond"` means terminate with `status`/`body`/`headers`.
 */
export interface EnforcementPlan {
  kind: "pass" | "respond";
  headers: Record<string, string>;
  status?: number;
  body?: string;
  /** Tarpit delay (already awaited by `handle`) in milliseconds. */
  delayMs?: number;
}

/** Coarse, page-safe traffic class (see analytics.ts and `exposeTrafficClass`). */
export type TrafficClass = "human" | "automated";

export interface Decision {
  verdict: Verdict;
  requestId: string;
  /** Effective mode: the decision API's, else the configured default ("off" when the SDK is switched off). */
  mode: Mode;
  /** True when the plan reflects enforcement (never true in monitor mode). */
  enforced: boolean;
  source: DecisionSource;
  plan: EnforcementPlan;
  score?: number;
  family?: string | null;
  verified?: boolean;
  ttl?: number;
  reason?: string;
  /** Set when onError is "allow-flagged" and the API was unreachable. */
  flagged?: boolean;
  /**
   * Pay-per-crawl (beta): set when the decision was a charge decision —
   * true for a charged allow, false for a payment demand or a would-charge.
   */
  charged?: boolean;
  /**
   * Bot-free analytics (opt-in): "human" or "automated", set only when
   * `exposeTrafficClass` is on, the plan passes, and the SDK classified the
   * request (never on bypass / no key / error / off).
   */
  trafficClass?: TrafficClass;
}

/** Minimal structural shape of an inbound request handed to `handle`. */
export interface IncomingRequestLike {
  /**
   * The socket peer address. Without `trustedProxies` it is the client IP
   * (headers are never read); with it, it is the peer the x-forwarded-for
   * walk starts from.
   */
  ip?: string | null;
  method?: string;
  /** Path (preferred). When absent, derived from `url`. */
  path?: string;
  url?: string;
  headers?: HeadersInput;
  /**
   * node:http2 only (optional): the request's `Http2Stream` (`req.stream` on
   * an `Http2ServerRequest`) and its `rawHeaders`, for the native HTTP/2
   * fingerprint capture. Passing the `Http2ServerRequest` itself also works.
   */
  stream?: unknown;
  rawHeaders?: unknown;
}

/** HTTP/2 fingerprint options (see README "HTTP/2 fingerprint"). */
export interface H2Options {
  /**
   * Request header a fronting proxy puts the client's HTTP/2 fingerprint in.
   * Default `x-h2-fingerprint`; `false` disables forwarding.
   */
  header?: string | false;
  /**
   * Native capture on node:http2. `"auto"` (default): only when the request
   * carries no proxy headers (`x-forwarded-for`, `forwarded`, `via`,
   * `x-real-ip`). `"always"`: also behind a proxy. `"off"`: never.
   */
  native?: "auto" | "always" | "off";
}

export type HeadersInput =
  | { get(name: string): string | null }
  | Record<string, string | string[] | undefined>
  | Array<[string, string]>;

/** Request facts handed to `onDecision` next to the decision. */
export interface DecisionContext {
  path: string;
  method: string;
  /** Client IP as extracted (see `trustedProxies`); null before extraction (bypass, no key, off). */
  ip: string | null;
  ua: string | null;
  /** Wall time `handle()` took in ms, tarpit delay included. */
  latencyMs: number;
  /** Round trip of the decide call in ms, only when one was made. */
  decideLatencyMs?: number;
}

/** Where the license stands; see `Fencepost.status()`. */
export type LicenseState =
  | "off"
  | "no-key"
  | "loading"
  | "ok"
  | "payment-required"
  /** The API refused the key (401 or another 4xx that is not 402). */
  | "rejected"
  | "unreachable"
  | "expired";

/** A snapshot of the SDK's internal state for status pages and diagnostics. */
export interface FencepostStatus {
  /** Package version. */
  version: string;
  /** Configured mode (the decision API's mode wins per decision). */
  mode: Mode;
  apiUrl: string;
  site: string | null;
  license: {
    state: LicenseState;
    /** Claims of the license JWT that are safe to show: site, plan, region, tables. */
    claims: Record<string, string> | null;
    fetchedAt: number | null;
    expiresAt: number | null;
    lastAttemptAt: number | null;
    lastError: string | null;
  };
  /** Version of the operator tables in use, if any. */
  tablesVersion: string | null;
  /** Whether the license carried a policy snapshot (fast-path verdicts need one). */
  policySnapshot: boolean;
  decide: {
    url: string;
    calls: number;
    /** Non-2xx answers, malformed bodies and network errors. */
    errors: number;
    /** Calls aborted at the 25 ms deadline (a subset of `errors`). */
    timeouts: number;
    lastLatencyMs: number | null;
    lastOkAt: number | null;
    lastError: string | null;
    lastErrorAt: number | null;
  };
  events: {
    queued: number;
    /** Rows queued since start (after sampling). */
    recorded: number;
    /** Rows accepted by the API (2xx). */
    sent: number;
    batches: number;
    /** Batches the API refused or that failed on the network. */
    failed: number;
    /** Rows dropped because there was no license at flush time. */
    dropped: number;
    lastFlushAt: number | null;
    lastError: string | null;
  };
  /**
   * The idle keep-alive (`keepAlive` option): "on", "off" (switched off, mode
   * "off" or no key) or "unavailable" (edge, Workers, serverless), with the
   * reason. Where it is not on, an idle site shows "stale" in the dashboard.
   */
  keepAlive: {
    state: "on" | "off" | "unavailable";
    reason: string | null;
    intervalMs: number;
    sent: number;
    failed: number;
    lastSentAt: number | null;
    lastOkAt: number | null;
    lastError: string | null;
  };
  /** Decisions since start, by source. */
  decisions: Record<DecisionSource, number>;
  /** The most recent problem of any kind, for a one-line status display. */
  lastError: { at: number; where: "license" | "decide" | "events"; message: string } | null;
}

export interface FencepostConfig {
  /** Fencepost secret key (sk_...). Missing key => SDK is a warn-once no-op. */
  key: string | undefined;
  /** API base URL. Default: env FENCEPOST_API_URL or https://api.fencepost.dev */
  apiUrl?: string;
  /** Site identifier sent with decide/events calls. */
  site?: string;
  /**
   * "monitor" (default) or "enforce": the mode used when a decision carries
   * none of its own (fast-path, fail-open). Whenever the decision API returns
   * a mode — the route rule's mode set in the dashboard — the SDK follows it.
   * "off": kill switch, the SDK does nothing (no API calls, no events, no
   * headers). Any other value falls back to "monitor".
   */
  mode?: Mode;
  /**
   * Route patterns ("/blog/:path*", "/docs/*"). Non-matching requests bypass
   * everything. Matched case-insensitively against the normalised path.
   */
  routes?: string[];
  /** Behaviour when the decide call times out or fails. Default "allow". */
  onError?: OnError;
  /** Optional path for persisting the license/tables cache to disk. */
  cachePath?: string;
  /** Tarpit delay in ms (capped at 5000). Default 2000. */
  tarpitMs?: number;
  /** Max verdict-cache entries. Default 10000. */
  maxCacheEntries?: number;
  /**
   * Bot-free analytics (default false): expose a coarse "human" | "automated"
   * class on pass decisions as `decision.trafficClass` and the
   * `x-fencepost-traffic` response header, for `analyticsSnippet()`. Never
   * exposes scores or families. See the README before turning it on.
   */
  exposeTrafficClass?: boolean;
  /** HTTP/2 fingerprint sources (proxy header, node:http2 capture). */
  h2?: H2Options;
  /**
   * Proxies whose x-forwarded-for entries are believed: CIDRs or addresses,
   * `"loopback"`, `"private"`, or a platform whose client-IP header is
   * authoritative (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`; counted
   * only without a socket peer, from the platform's published ranges or
   * through a trusted proxy). x-forwarded-for is walked from the right; the
   * first address outside these ranges is the client. Unset: the socket
   * address only, no header is read (a one-time warning when x-forwarded-for
   * is present). The Next.js adapter auto-detects Vercel and Netlify.
   * README "Client IP and proxies".
   */
  trustedProxies?: string[];
  /**
   * Called after every decision (bypassed, no-op and kill-switch ones too)
   * with the decision and the request facts it was made from, for logging
   * and status pages. Never awaited; errors thrown here are swallowed.
   */
  onDecision?: (decision: Decision, context: DecisionContext) => void;
  /**
   * Idle keep-alive: about every 5 minutes without other calls, a cheap
   * authenticated POST /v1/heartbeat, so an idle site shows "connected"
   * instead of "stale". Unset: on in a long-lived Node.js process, off where
   * no background timer can run (edge runtime, Cloudflare Workers, AWS
   * Lambda / Cloud Functions; `status().keepAlive.reason` says why).
   * `true` forces it on (e.g. Next.js middleware under a self-hosted
   * `next start`, which runs in the edge sandbox of a long-lived server);
   * `false` switches it off. The timer never keeps the process alive.
   */
  keepAlive?: boolean;
  /** Test hook: keep-alive interval (default 5 min). */
  keepAliveMs?: number;
  /** Test hook: license fetch budget (default 10 s). */
  licenseTimeoutMs?: number;
  /** Test hook: first bootstrap license retry delay (default 5 s, doubling up to 5 min). */
  licenseRetryMs?: number;
  /** Test hook: custom fetch implementation. */
  fetchImpl?: typeof fetch;
  /** Test hook: event flush interval (default 5000 ms). */
  flushIntervalMs?: number;
  /** Test hook: license refresh interval (default 6 h). */
  licenseRefreshMs?: number;
  /** Test hook: max time handle() waits for the boot license fetch (default 500 ms). */
  readyTimeoutMs?: number;
}

export interface Fencepost {
  handle(request: IncomingRequestLike): Promise<Decision>;
  /** A snapshot of license, decide, event and decision counters. Never throws. */
  status(): FencepostStatus;
  close(): void;
}
