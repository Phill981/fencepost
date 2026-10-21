import {
  canChallenge,
  challengeHeaders,
  challengePage,
} from "./challenge.js";
import { compileTrustedProxies, type TrustConfig } from "./clientip.js";
import { extract, headerValues, resolvePath, resolveQuery } from "./extract.js";
import { safeReturnTo } from "./path.js";
import { applyTrafficClass } from "./analytics.js";
import { fastPath } from "./fastpath.js";
import { EventReporter } from "./events.js";
import { errorMessage, LicenseManager } from "./license.js";
import { KEEPALIVE_INTERVAL_MS, KeepAlive, keepAliveUnavailableReason } from "./keepalive.js";
import { SDK_VERSION } from "./version.js";
import { isChargeResponse, safeDecideBody, safeDecideHeaders } from "./paycrawl.js";
import { matchesRoute } from "./routes.js";
import { VerdictCache, verdictCacheKey } from "./verdictCache.js";
import type {
  DecideResponse,
  Decision,
  DecisionContext,
  DecisionSource,
  EnforcementPlan,
  Features,
  Fencepost,
  FencepostConfig,
  FencepostStatus,
  DecisionMode,
  IncomingRequestLike,
  Mode,
  Verdict,
} from "./types.js";

/** Hard timeout for the decide call. */
export const DECIDE_TIMEOUT_MS = 25;
export const MAX_TARPIT_MS = 5000;
const DEFAULT_TARPIT_MS = 2000;

const FORWARDED_FOR_WARNING =
  "[fencepost] requests carry X-Forwarded-For but trustedProxies is not set: the client IP " +
  "is the socket address only and X-Forwarded-For is ignored. Behind a proxy, set " +
  "trustedProxies (README \"Client IP and proxies\").";

function warn(message: string): void {
  try {
    console.warn(message.startsWith("[fencepost]") ? message : `[fencepost] ${message}`);
  } catch {
    /* ignore */
  }
}
const DEFAULT_API_URL = "https://api.fencepost.dev";
const DEFAULT_READY_TIMEOUT_MS = 500;

const REQUEST_ID_HEADER = "x-fencepost-request-id";
const CACHE_HINT_HEADER = "x-fencepost-cache-hint";
const FLAGGED_HEADER = "x-fencepost-flagged";

const VERDICTS: readonly Verdict[] = ["allow", "limit", "cache", "tarpit", "block"];

const B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ";

/** ulid-like request id: 10 chars Crockford-base32 time + 16 chars random. */
export function generateRequestId(now: number = Date.now()): string {
  let t = Math.max(0, Math.floor(now));
  let time = "";
  for (let i = 0; i < 10; i++) {
    time = B32[t % 32] + time;
    t = Math.floor(t / 32);
  }
  let rand = "";
  for (let i = 0; i < 16; i++) {
    rand += B32[Math.floor(Math.random() * 32)];
  }
  return time + rand;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    try {
      const t = setTimeout(resolve, ms);
      (t as unknown as { unref?: () => void }).unref?.();
    } catch {
      resolve();
    }
  });
}

function isVerdict(value: unknown): value is Verdict {
  return typeof value === "string" && (VERDICTS as string[]).includes(value);
}

/**
 * The configured mode. "off" is the kill switch; anything that is not
 * "enforce" or "off" (a typo, an unset env var) falls back to "monitor".
 */
export function parseMode(value: unknown): Mode {
  const v = typeof value === "string" ? value.trim().toLowerCase() : "";
  return v === "enforce" || v === "off" ? v : "monitor";
}

/**
 * Precedence: a mode the decision API returned (the route rule's mode set in
 * the dashboard) always wins; the configured mode is only the default for
 * decisions that carry none (fast-path, cache entries without one, fail-open).
 */
export function effectiveMode(
  serverMode: unknown,
  configured: DecisionMode
): DecisionMode {
  return serverMode === "monitor" || serverMode === "enforce"
    ? serverMode
    : configured;
}

function envApiUrl(): string | undefined {
  try {
    return typeof process !== "undefined"
      ? process.env?.FENCEPOST_API_URL
      : undefined;
  } catch {
    return undefined;
  }
}

interface VerdictInfo {
  verdict: Verdict;
  challengeRequired?: boolean;
  challenge?: string;
  challengeDifficulty?: number;
  score?: number;
  family?: string | null;
  verified?: boolean;
  ttl?: number;
  reason?: string;
  status?: number;
  mode?: DecisionMode;
  /** Pay-per-crawl: allowlisted decide `headers` (see paycrawl.ts). */
  extraHeaders?: Record<string, string>;
  /** Pay-per-crawl: decide's 402 body, already length-checked. */
  body?: string;
  /** Pay-per-crawl: set only when the decision was a charge decision. */
  charged?: boolean;
}

/** Decide-call counters for `status()`. */
interface DecideStats {
  calls: number;
  errors: number;
  timeouts: number;
  lastLatencyMs: number | null;
  lastOkAt: number | null;
  lastError: string | null;
  lastErrorAt: number | null;
}

function emptyKeepAlive() {
  return {
    intervalMs: KEEPALIVE_INTERVAL_MS,
    sent: 0,
    failed: 0,
    lastSentAt: null,
    lastOkAt: null,
    lastError: null,
  };
}

function emptyDecisionCounters(): Record<DecisionSource, number> {
  return { fastpath: 0, cache: 0, api: 0, error: 0, noop: 0, bypass: 0, off: 0 };
}

/** Ordered header pairs as a lowercase lookup. */
function headerRecord(hdr: Array<[string, string]>): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [name, value] of hdr) out[name.toLowerCase()] = value;
  return out;
}

class FencepostCore implements Fencepost {
  private readonly apiUrl: string;
  private readonly mode: DecisionMode;
  private readonly off: boolean;
  private readonly onError: "allow" | "allow-flagged";
  private readonly routes: string[] | undefined;
  private readonly tarpitMs: number;
  private readonly readyTimeoutMs: number;
  /**
   * When the boot wait ends for good: the license fetch started then plus
   * readyTimeoutMs. Requests wait at most until this instant, so a license
   * endpoint that hangs costs the first requests their share of one
   * readyTimeoutMs, never every request a full one.
   */
  private readyBy = 0;
  private readonly fetchImpl: typeof fetch;
  private readonly cache: VerdictCache<VerdictInfo>;
  private readonly license: LicenseManager | null;
  private readonly reporter: EventReporter | null;
  private readonly keepAlive: KeepAlive | null;
  private readonly keepAliveState: { state: "on" | "off" | "unavailable"; reason: string | null };
  private lastDecideAt: number | null = null;
  private readonly site: string | undefined;
  private readonly h2: FencepostConfig["h2"];
  private readonly exposeTrafficClass: boolean;
  private readonly onDecision: FencepostConfig["onDecision"];
  private readonly hasKey: boolean;
  private warnedNoKey = false;
  private readonly trust: TrustConfig | null;
  private warnedForwardedFor = false;
  private closed = false;
  private readonly decideStats: DecideStats = {
    calls: 0,
    errors: 0,
    timeouts: 0,
    lastLatencyMs: null,
    lastOkAt: null,
    lastError: null,
    lastErrorAt: null,
  };
  private readonly decisionCounters = emptyDecisionCounters();
  // Set by decide() for the request in flight; read once by handle(). The
  // request path is sequential per call, so a field is enough.
  private lastDecideLatencyMs: number | undefined;

  constructor(config: FencepostConfig) {
    this.apiUrl = (config.apiUrl ?? envApiUrl() ?? DEFAULT_API_URL).replace(/\/+$/, "");
    const mode = parseMode(config.mode);
    this.off = mode === "off";
    this.mode = mode === "enforce" ? "enforce" : "monitor";
    this.onError = config.onError === "allow-flagged" ? "allow-flagged" : "allow";
    this.routes = config.routes;
    this.tarpitMs = Math.min(
      Math.max(0, config.tarpitMs ?? DEFAULT_TARPIT_MS),
      MAX_TARPIT_MS
    );
    this.readyTimeoutMs = config.readyTimeoutMs ?? DEFAULT_READY_TIMEOUT_MS;
    this.fetchImpl = config.fetchImpl ?? fetch;
    this.cache = new VerdictCache<VerdictInfo>(config.maxCacheEntries ?? 10_000);
    this.site = config.site;
    this.h2 = config.h2;
    this.trust = Array.isArray(config.trustedProxies)
      ? compileTrustedProxies(config.trustedProxies)
      : null;
    if (this.trust && this.trust.invalid.length > 0) {
      warn(`trustedProxies: ignoring ${this.trust.invalid.map((e) => JSON.stringify(e)).join(", ")} (not a preset, address or CIDR)`);
    }
    this.exposeTrafficClass = config.exposeTrafficClass === true;
    this.onDecision = typeof config.onDecision === "function" ? config.onDecision : undefined;
    const key = typeof config.key === "string" && config.key.length > 0 ? config.key : null;
    this.hasKey = key !== null;

    // "off" starts nothing: no license fetch, no event reporter.
    if (!this.off && key !== null) {
      this.license = new LicenseManager({
        key,
        apiUrl: this.apiUrl,
        fetchImpl: this.fetchImpl,
        cachePath: config.cachePath,
        refreshIntervalMs: config.licenseRefreshMs,
        fetchTimeoutMs: config.licenseTimeoutMs,
        bootstrapRetryMs: config.licenseRetryMs,
      });
      this.readyBy = Date.now() + this.readyTimeoutMs;
      void this.license.start();
      this.reporter = new EventReporter({
        apiUrl: this.apiUrl,
        getJwt: () => this.license?.getJwt() ?? null,
        fetchImpl: this.fetchImpl,
        flushIntervalMs: config.flushIntervalMs,
      });
    } else {
      this.license = null;
      this.reporter = null;
    }

    const unavailable = config.keepAlive === true ? null : keepAliveUnavailableReason();
    if (!this.license) {
      this.keepAlive = null;
      this.keepAliveState = { state: "off", reason: this.off ? "mode is off" : "no key configured" };
    } else if (config.keepAlive === false) {
      this.keepAlive = null;
      this.keepAliveState = { state: "off", reason: "keepAlive: false" };
    } else if (unavailable !== null) {
      this.keepAlive = null;
      this.keepAliveState = { state: "unavailable", reason: unavailable };
    } else {
      this.keepAlive = new KeepAlive({
        apiUrl: this.apiUrl,
        getJwt: () => this.license?.getJwt() ?? null,
        lastContactAt: () => {
          const flushed = this.reporter?.status().lastFlushAt ?? null;
          if (this.lastDecideAt === null) return flushed;
          return flushed === null ? this.lastDecideAt : Math.max(flushed, this.lastDecideAt);
        },
        fetchImpl: this.fetchImpl,
        intervalMs: config.keepAliveMs,
      });
      this.keepAliveState = { state: "on", reason: null };
      this.keepAlive.start();
    }
  }

  /**
   * The single request-path entry point. NEVER throws and never blocks on
   * reporting; every failure path resolves to an allow decision (fail-open).
   */
  async handle(request: IncomingRequestLike): Promise<Decision> {
    const started = Date.now();
    this.lastDecideLatencyMs = undefined;
    let decision: Decision;
    // Kill switch: no processing, no network, no events, no headers.
    if (this.off) decision = offDecision();
    else {
      try {
        decision = await this.handleInner(request);
      } catch {
        decision = this.passDecision(generateRequestId(), "error", this.mode);
      }
    }
    this.decisionCounters[decision.source] += 1;
    if (this.onDecision) {
      try {
        this.onDecision(decision, this.context(request, started));
      } catch {
        /* customer hook errors never break the request */
      }
    }
    return decision;
  }

  /** Never throws. */
  status(): FencepostStatus {
    const license = this.license?.status();
    const events = this.reporter?.status();
    const d = this.decideStats;
    const licenseState = this.off ? "off" : !this.hasKey ? "no-key" : (license?.state ?? "loading");
    const candidates: FencepostStatus["lastError"][] = [
      license?.lastError && license.lastErrorAt !== null
        ? { at: license.lastErrorAt, where: "license", message: license.lastError }
        : null,
      d.lastError && d.lastErrorAt !== null
        ? { at: d.lastErrorAt, where: "decide", message: d.lastError }
        : null,
      events?.lastError && events.lastErrorAt !== null
        ? { at: events.lastErrorAt, where: "events", message: events.lastError }
        : null,
    ];
    let lastError: FencepostStatus["lastError"] = null;
    for (const c of candidates) if (c && (!lastError || c.at > lastError.at)) lastError = c;
    return {
      version: SDK_VERSION,
      mode: this.off ? "off" : this.mode,
      apiUrl: this.apiUrl,
      site: this.site ?? null,
      license: {
        state: licenseState,
        claims: license?.claims ?? null,
        fetchedAt: license?.fetchedAt ?? null,
        expiresAt: license?.expiresAt ?? null,
        lastAttemptAt: license?.lastAttemptAt ?? null,
        lastError: license?.lastError ?? null,
      },
      tablesVersion: this.license?.getTables()?.version ?? null,
      policySnapshot: this.license?.getPolicy() != null,
      decide: {
        url: `${this.apiUrl}/v1/decide`,
        calls: d.calls,
        errors: d.errors,
        timeouts: d.timeouts,
        lastLatencyMs: d.lastLatencyMs,
        lastOkAt: d.lastOkAt,
        lastError: d.lastError,
        lastErrorAt: d.lastErrorAt,
      },
      events: {
        queued: events?.queued ?? 0,
        recorded: events?.recorded ?? 0,
        sent: events?.sent ?? 0,
        batches: events?.batches ?? 0,
        failed: events?.failed ?? 0,
        dropped: events?.dropped ?? 0,
        lastFlushAt: events?.lastFlushAt ?? null,
        lastError: events?.lastError ?? null,
      },
      keepAlive: {
        ...this.keepAliveState,
        ...(this.keepAlive?.status() ?? emptyKeepAlive()),
      },
      decisions: { ...this.decisionCounters },
      lastError,
    };
  }

  private context(request: IncomingRequestLike, started: number): DecisionContext {
    let path = "/";
    let method = "GET";
    let ip: string | null = null;
    let ua: string | null = null;
    try {
      path = resolvePath(request);
      method = (request.method ?? "GET").toUpperCase();
      // Bypass, no-op and off decisions never extracted anything; the hook
      // still gets the two facts needed to tell requests apart.
      const f = extract(request, undefined, this.trust);
      ip = f.ip;
      ua = f.ua;
    } catch {
      /* best effort */
    }
    return {
      path,
      method,
      ip,
      ua,
      latencyMs: Math.max(0, Date.now() - started),
      ...(this.lastDecideLatencyMs !== undefined
        ? { decideLatencyMs: this.lastDecideLatencyMs }
        : {}),
    };
  }

  close(): void {
    try {
      this.closed = true;
      this.reporter?.close();
      this.license?.stop();
      this.keepAlive?.stop();
    } catch {
      /* never throws */
    }
  }

  private async handleInner(request: IncomingRequestLike): Promise<Decision> {
    const requestId = generateRequestId();

    // Route filter: non-matching requests are allowed without any processing.
    const path = resolvePath(request);
    if (!matchesRoute(path, this.routes)) {
      return {
        verdict: "allow",
        requestId,
        mode: this.mode,
        enforced: false,
        source: "bypass",
        plan: { kind: "pass", headers: {} },
      };
    }

    if (
      !this.trust &&
      !this.warnedForwardedFor &&
      headerValues(request.headers, "x-forwarded-for").length > 0
    ) {
      this.warnedForwardedFor = true;
      warn(FORWARDED_FOR_WARNING);
    }

    // No key configured, or instance closed: warn once, no-op.
    if (!this.license || this.closed) {
      if (!this.warnedNoKey && !this.closed) {
        this.warnedNoKey = true;
        try {
          console.warn(
            "[fencepost] no key configured; SDK is a no-op (requests pass through)"
          );
        } catch {
          /* ignore */
        }
      }
      return this.passDecision(requestId, "noop", this.mode);
    }

    // Wait briefly for the boot license fetch; never block the request path.
    const wait = this.readyBy - Date.now();
    if (wait > 0) await Promise.race([this.license.whenReady(), sleep(wait)]);
    const jwt = this.license.getJwt();
    if (!jwt) {
      // 402 / expired / not yet loaded: fail-open no-op.
      return this.passDecision(requestId, "noop", this.mode);
    }

    const features = extract(request, this.h2, this.trust);

    let info: VerdictInfo;
    let source: DecisionSource;
    let flagged = false;

    const fp = fastPath(features, this.license.getTables(), this.license.getPolicy());
    if (fp) {
      info = fp;
      source = "fastpath";
    } else {
      const key = verdictCacheKey(features.ip, features.ua, features.method, features.path);
      const cached = this.cache.get(key);
      if (cached) {
        info = cached;
        source = "cache";
      } else {
        const api = await this.decide(features, requestId, jwt);
        if (api) {
          const charge = isChargeResponse(api);
          info = {
            verdict: api.verdict,
            score: api.score,
            family: api.family,
            verified: api.verified,
            ttl: api.ttl,
            reason: api.reason,
            status: api.status,
            mode: api.mode,
            challengeRequired: api.challenge_required,
            challenge: api.challenge,
            challengeDifficulty: api.challenge_difficulty,
            extraHeaders: safeDecideHeaders(api.headers),
            body: safeDecideBody(api.body) ?? undefined,
            charged: charge || typeof api.charged === "boolean" ? api.charged === true : undefined,
          };
          source = "api";
          // A challenge is per-navigation, so a challenged verdict is never
          // cached: the next request must get its own token. A pay-per-crawl
          // decision is never cached either (decide sends ttl 0): every
          // request is priced and ledgered.
          if (
            typeof api.ttl === "number" &&
            api.ttl > 0 &&
            !api.challenge_required &&
            !charge
          ) {
            this.cache.set(key, info, api.ttl);
          }
        } else {
          // Timeout or error: fail-open per configured onError.
          info = { verdict: "allow", reason: "decide-unavailable" };
          source = "error";
          flagged = this.onError === "allow-flagged";
        }
      }
    }

    const mode = effectiveMode(info.mode, this.mode);

    // Behaviour 4b: the opt-in client challenge. Only ever on an HTML
    // document the visitor navigated to, never on an API call or an asset,
    // and at most once per navigation.
    // The reload marker lives in the query, which features.path no longer
    // carries — check and preserve the full target.
    const query = resolveQuery(request);
    const target = query ? `${features.path}?${query}` : features.path;
    if (
      info.challengeRequired &&
      info.challenge &&
      canChallenge(target, headerRecord(features.hdr))
    ) {
      const page = this.challengeDecision(info, target, requestId, mode);
      if (page) {
        this.report(features, page);
        return page;
      }
    }

    const decision = await this.buildDecision(
      info,
      source,
      mode,
      requestId,
      flagged
    );
    this.report(features, decision);
    // Opt-in coarse class for the page's analytics tag (after reporting:
    // events never change because of it).
    if (this.exposeTrafficClass) applyTrafficClass(decision);
    return decision;
  }

  /** Behaviour 3: POST /v1/decide with a hard 25 ms timeout. Never throws. */
  private async decide(
    features: Features,
    requestId: string,
    jwt: string
  ): Promise<DecideResponse | null> {
    const stats = this.decideStats;
    const started = Date.now();
    stats.calls += 1;
    this.lastDecideAt = started;
    const fail = (message: string, timeout = false): null => {
      stats.errors += 1;
      if (timeout) stats.timeouts += 1;
      stats.lastError = message;
      stats.lastErrorAt = Date.now();
      stats.lastLatencyMs = Date.now() - started;
      this.lastDecideLatencyMs = stats.lastLatencyMs;
      return null;
    };
    try {
      const controller = new AbortController();
      let timedOut = false;
      const timer = setTimeout(() => {
        timedOut = true;
        controller.abort();
      }, DECIDE_TIMEOUT_MS);
      (timer as unknown as { unref?: () => void }).unref?.();
      try {
        const res = await this.fetchImpl(`${this.apiUrl}/v1/decide`, {
          method: "POST",
          signal: controller.signal,
          headers: {
            authorization: `Bearer ${jwt}`,
            "content-type": "application/json",
          },
          body: JSON.stringify({
            site: this.site ?? null,
            rid: requestId,
            ip: features.ip,
            method: features.method,
            // A signed request sends the exact path its signature covers;
            // the decision API normalises it before matching routes.
            path: signedPath(features),
            ua: features.ua,
            authority: features.authority ?? undefined,
            hdr: features.hdr,
            ja4: null,
            tok: features.tok,
            h2: features.h2 ?? undefined,
          }),
        });
        if (!res.ok) return fail(`decide returned HTTP ${res.status}`);
        const body = (await res.json()) as DecideResponse;
        if (!body || !isVerdict(body.verdict)) return fail("decide returned no verdict");
        stats.lastLatencyMs = Date.now() - started;
        stats.lastOkAt = Date.now();
        this.lastDecideLatencyMs = stats.lastLatencyMs;
        return body;
      } catch (err) {
        return fail(
          timedOut ? `decide timed out after ${DECIDE_TIMEOUT_MS} ms` : errorMessage(err),
          timedOut
        );
      } finally {
        clearTimeout(timer);
      }
    } catch {
      return null; // never throws: fail-open
    }
  }

  /**
   * Serve the proof-of-work page. Returns null when anything is off, so the
   * request simply continues: a challenge is never worth failing a request.
   */
  private challengeDecision(
    info: VerdictInfo,
    returnTo: string,
    requestId: string,
    mode: DecisionMode
  ): Decision | null {
    try {
      // Monitor mode records what would have happened; it never interrupts.
      if (mode !== "enforce") return null;
      const html = challengePage({
        token: info.challenge as string,
        difficulty: info.challengeDifficulty ?? 16,
        // Keep the visitor's query (/search?q=x) through the reload.
        returnTo: safeReturnTo(returnTo),
      });
      return {
        verdict: info.verdict,
        requestId,
        mode,
        enforced: true,
        source: "api",
        score: info.score,
        family: info.family,
        verified: info.verified,
        reason: "challenge",
        plan: {
          kind: "respond",
          status: 200,
          headers: {
            ...challengeHeaders(),
            [REQUEST_ID_HEADER]: requestId,
          },
          body: html,
        },
      };
    } catch {
      return null;
    }
  }

  /** Behaviour 4: enforcement planning. In monitor mode, never enforce. */
  private async buildDecision(
    info: VerdictInfo,
    source: DecisionSource,
    mode: DecisionMode,
    requestId: string,
    flagged: boolean
  ): Promise<Decision> {
    const headers: Record<string, string> = { [REQUEST_ID_HEADER]: requestId };
    if (flagged) headers[FLAGGED_HEADER] = "1";

    let plan: EnforcementPlan = { kind: "pass", headers };
    let enforced = false;

    if (mode === "enforce") {
      // Pay-per-crawl headers (crawler-price on a 402, crawler-charged on a
      // charged allow). Allowlisted to crawler-* names, never in monitor mode.
      const extra = info.extraHeaders ?? {};
      for (const [name, value] of Object.entries(extra)) {
        if (!(name in headers)) headers[name] = value;
      }
      switch (info.verdict) {
        case "allow":
          break;
        case "cache":
          // Serving snapshots is the platform's job in v1: pass with a hint.
          headers[CACHE_HINT_HEADER] =
            typeof info.ttl === "number" && info.ttl > 0 ? String(info.ttl) : "1";
          enforced = true;
          break;
        case "limit": {
          const retryAfter =
            typeof info.ttl === "number" && info.ttl > 0 ? info.ttl : 60;
          plan = {
            kind: "respond",
            status: 429,
            headers: {
              ...headers,
              "retry-after": String(retryAfter),
              "content-type": "text/plain; charset=utf-8",
            },
            body: `Too many requests. (fencepost request ${requestId})\n`,
          };
          enforced = true;
          break;
        }
        case "tarpit": {
          const delayMs = this.tarpitMs;
          if (delayMs > 0) await sleep(delayMs);
          plan = { kind: "pass", headers, delayMs };
          enforced = true;
          break;
        }
        case "block": {
          const status =
            typeof info.status === "number" && info.status >= 400
              ? info.status
              : this.license?.getPolicy()?.block_status ?? 403;
          plan = {
            kind: "respond",
            status,
            headers: { ...headers, "content-type": "text/plain; charset=utf-8" },
            body: info.body
              ? `${info.body}${info.body.endsWith("\n") ? "" : "\n"}(fencepost request ${requestId})\n`
              : `Access denied. (fencepost request ${requestId})\n`,
          };
          enforced = true;
          break;
        }
      }
    }

    return {
      verdict: info.verdict,
      requestId,
      mode,
      enforced,
      source,
      plan,
      score: info.score,
      family: info.family ?? null,
      verified: info.verified,
      ttl: info.ttl,
      reason: info.reason,
      flagged: flagged || undefined,
      charged: info.charged,
    };
  }

  private passDecision(
    requestId: string,
    source: DecisionSource,
    mode: Mode
  ): Decision {
    return {
      verdict: "allow",
      requestId,
      mode,
      enforced: false,
      source,
      plan: { kind: "pass", headers: { [REQUEST_ID_HEADER]: requestId } },
    };
  }

  private report(features: Features, decision: Decision): void {
    try {
      this.reporter?.record({
        rid: decision.requestId,
        ts: Date.now(),
        site: this.site,
        ip: features.ip,
        ua: features.ua,
        path: features.path,
        method: features.method,
        verdict: decision.verdict,
        source: decision.source,
        mode: decision.mode,
        family: decision.family,
        // Without this every Node row reads verified=0 in analytics, which
        // misfiles verified crawlers as unverified on every chart.
        verified: decision.verified,
        score: decision.score,
        flagged: decision.flagged,
        // Pay-per-crawl: only on charge decisions (true = a charged allow).
        charged: decision.charged,
        referer_host: features.refererHost ?? "",
      });
    } catch {
      /* never throws */
    }
  }
}

/** The path sent to /v1/decide (with the query only for signed requests). */
function signedPath(f: Features): string {
  const path = f.rawPath ?? f.path;
  return f.query ? `${path}?${f.query}` : path;
}

/** What `mode: "off"` returns for every request: pass, with nothing added. */
function offDecision(): Decision {
  return {
    verdict: "allow",
    requestId: generateRequestId(),
    mode: "off",
    enforced: false,
    source: "off",
    plan: { kind: "pass", headers: {} },
  };
}

/**
 * Create a Fencepost instance.
 *
 * `handle` never throws and never blocks on reporting: every internal
 * failure resolves to an allow decision (fail-open).
 */
export function createFencepost(config: FencepostConfig): Fencepost {
  try {
    return new FencepostCore(config ?? { key: undefined });
  } catch {
    // Even construction failures must not break the customer app.
    return {
      async handle(): Promise<Decision> {
        const requestId = generateRequestId();
        return {
          verdict: "allow",
          requestId,
          mode: "monitor",
          enforced: false,
          source: "error",
          plan: { kind: "pass", headers: {} },
        };
      },
      status(): FencepostStatus {
        return {
          version: SDK_VERSION,
          mode: "monitor",
          apiUrl: DEFAULT_API_URL,
          site: null,
          license: {
            state: "no-key",
            claims: null,
            fetchedAt: null,
            expiresAt: null,
            lastAttemptAt: null,
            lastError: "construction failed",
          },
          tablesVersion: null,
          policySnapshot: false,
          decide: {
            url: `${DEFAULT_API_URL}/v1/decide`,
            calls: 0,
            errors: 0,
            timeouts: 0,
            lastLatencyMs: null,
            lastOkAt: null,
            lastError: null,
            lastErrorAt: null,
          },
          events: {
            queued: 0,
            recorded: 0,
            sent: 0,
            batches: 0,
            failed: 0,
            dropped: 0,
            lastFlushAt: null,
            lastError: null,
          },
          keepAlive: { state: "off", reason: "construction failed", ...emptyKeepAlive() },
          decisions: emptyDecisionCounters(),
          lastError: null,
        };
      },
      close(): void {
        /* nothing to do */
      },
    };
  }
}
