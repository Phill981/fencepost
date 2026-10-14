import type { PolicySnapshot, Tables, DecideResponse } from "../src/types.js";

export function makeJwt(expSecondsFromNow = 24 * 3600): string {
  const b64 = (o: object) =>
    Buffer.from(JSON.stringify(o)).toString("base64url");
  return `${b64({ alg: "none", typ: "JWT" })}.${b64({
    sub: "site_test",
    exp: Math.floor(Date.now() / 1000) + expSecondsFromNow,
  })}.sig`;
}

export const TEST_TABLES: Tables = {
  version: "v2025-10-01",
  families: [
    {
      id: "openai:gptbot",
      operator: "OpenAI",
      name: "GPTBot",
      ua_tokens: ["GPTBot"],
      purpose: "training",
      verify: ["ip"],
      ip_ranges: ["20.15.240.0/20", "2a01:4f8:1000::/36"],
      doc_url: "https://platform.openai.com/docs/gptbot",
    },
    {
      id: "anthropic:claudebot",
      operator: "Anthropic",
      name: "ClaudeBot",
      ua_tokens: ["ClaudeBot"],
      purpose: "training",
      verify: ["ip"],
      ip_ranges: ["160.79.104.0/23"],
      doc_url: "",
    },
  ],
  search_engines: [
    {
      id: "google:googlebot",
      ua_tokens: ["Googlebot"],
      rdns_suffixes: [".googlebot.com", ".google.com"],
    },
  ],
};

export const TEST_POLICY: PolicySnapshot = {
  families: { "openai:gptbot": "block" },
  purposes: { training: "block" },
  raw_tools: "block",
  block_status: 403,
};

export interface MockApiOptions {
  licenseStatus?: number;
  jwt?: string;
  tables?: Tables | string | null;
  policy?: PolicySnapshot | null;
  decide?: DecideResponse | ((init: RequestInit) => Promise<Response> | Response);
  decideStatus?: number;
}

export interface MockApi {
  fetch: typeof fetch;
  calls: { url: string; init: RequestInit | undefined }[];
  decideCalls: () => number;
  licenseCalls: () => number;
  tablesCalls: () => number;
  eventBodies: () => unknown[];
  lastDecideBody: () => unknown;
}

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

/** In-process fetch mock covering /v1/license, /v1/tables/:v, /v1/decide, /v1/events. */
export function makeApi(opts: MockApiOptions = {}): MockApi {
  const calls: { url: string; init: RequestInit | undefined }[] = [];
  const eventBodies: unknown[] = [];

  const mockFetch = (async (
    input: string | URL | Request,
    init?: RequestInit
  ): Promise<Response> => {
    const url = String(input instanceof Request ? input.url : input);
    calls.push({ url, init });
    const path = new URL(url).pathname;

    if (path === "/v1/license") {
      const status = opts.licenseStatus ?? 200;
      if (status !== 200) return new Response("", { status });
      return json({
        jwt: opts.jwt ?? makeJwt(),
        tables: opts.tables === undefined ? TEST_TABLES : opts.tables,
        policy: opts.policy === undefined ? TEST_POLICY : opts.policy,
      });
    }
    if (path.startsWith("/v1/tables/")) {
      return json(TEST_TABLES);
    }
    if (path === "/v1/decide") {
      if (typeof opts.decide === "function") {
        return await opts.decide(init ?? {});
      }
      if (opts.decideStatus && opts.decideStatus !== 200) {
        return new Response("", { status: opts.decideStatus });
      }
      return json(
        opts.decide ?? {
          verdict: "allow",
          score: 0.1,
          family: null,
          verified: false,
          ttl: 60,
          reason: "default",
          status: 0,
          mode: undefined,
        }
      );
    }
    if (path === "/v1/events") {
      try {
        eventBodies.push(JSON.parse(String(init?.body ?? "{}")));
      } catch {
        eventBodies.push(null);
      }
      return json({ ok: true });
    }
    return new Response("not found", { status: 404 });
  }) as typeof fetch;

  return {
    fetch: mockFetch,
    calls,
    decideCalls: () => calls.filter((c) => c.url.includes("/v1/decide")).length,
    licenseCalls: () => calls.filter((c) => c.url.includes("/v1/license")).length,
    tablesCalls: () => calls.filter((c) => c.url.includes("/v1/tables/")).length,
    eventBodies: () => eventBodies,
    lastDecideBody: () => {
      const last = [...calls].reverse().find((c) => c.url.includes("/v1/decide"));
      return last ? JSON.parse(String(last.init?.body ?? "null")) : null;
    },
  };
}

/** A decide responder that hangs past the timeout and honours abort. */
export function hangingDecide(delayMs = 200): (init: RequestInit) => Promise<Response> {
  return (init: RequestInit) =>
    new Promise<Response>((resolve, reject) => {
      const t = setTimeout(
        () => resolve(json({ verdict: "block", ttl: 60 })),
        delayMs
      );
      const signal = init.signal as AbortSignal | null | undefined;
      signal?.addEventListener("abort", () => {
        clearTimeout(t);
        reject(new DOMException("The operation was aborted.", "AbortError"));
      });
    });
}
