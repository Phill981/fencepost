import { describe, expect, it, vi } from "vitest";
import { createFencepost, DECIDE_TIMEOUT_MS } from "../src/core.js";
import type { FencepostConfig, IncomingRequestLike } from "../src/types.js";
import {
  hangingDecide,
  makeApi,
  type MockApiOptions,
} from "./helpers.js";

function instance(
  apiOpts: MockApiOptions = {},
  config: Partial<FencepostConfig> = {}
) {
  const api = makeApi(apiOpts);
  const fp = createFencepost({
    key: "sk_test",
    apiUrl: "https://api.test",
    mode: "enforce",
    fetchImpl: api.fetch,
    tarpitMs: 40,
    ...config,
  });
  return { api, fp };
}

function browserRequest(overrides: Partial<IncomingRequestLike> = {}): IncomingRequestLike {
  return {
    ip: "198.51.100.10",
    method: "GET",
    path: "/blog/post",
    headers: {
      "user-agent": "Mozilla/5.0 (Macintosh) Safari/605.1",
      accept: "text/html",
    },
    ...overrides,
  };
}

describe("core: decide + enforce", () => {
  it("applies an API block verdict in enforce mode (403 + request id)", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 30 } });
    const d = await fp.handle(browserRequest());
    expect(d.verdict).toBe("block");
    expect(d.source).toBe("api");
    expect(d.enforced).toBe(true);
    expect(d.plan.kind).toBe("respond");
    expect(d.plan.status).toBe(403);
    expect(d.plan.headers["x-fencepost-request-id"]).toBe(d.requestId);
    expect(d.plan.body).toContain(d.requestId);
    expect(api.decideCalls()).toBe(1);
    fp.close();
  });

  it("honours a policy-provided block status", async () => {
    const { fp } = instance({
      decide: { verdict: "block", status: 410, ttl: 0 },
    });
    const d = await fp.handle(browserRequest());
    expect(d.plan.status).toBe(410);
    fp.close();
  });

  it("limit responds 429 with Retry-After", async () => {
    const { fp } = instance({ decide: { verdict: "limit", ttl: 120 } });
    const d = await fp.handle(browserRequest());
    expect(d.plan.kind).toBe("respond");
    expect(d.plan.status).toBe(429);
    expect(d.plan.headers["retry-after"]).toBe("120");
    fp.close();
  });

  it("cache passes through with X-Fencepost-Cache-Hint", async () => {
    const { fp } = instance({ decide: { verdict: "cache", ttl: 300 } });
    const d = await fp.handle(browserRequest());
    expect(d.plan.kind).toBe("pass");
    expect(d.enforced).toBe(true);
    expect(d.plan.headers["x-fencepost-cache-hint"]).toBe("300");
    fp.close();
  });

  it("tarpit delays (<=5 s) and then passes", async () => {
    const { fp } = instance({ decide: { verdict: "tarpit", ttl: 0 } });
    const started = Date.now();
    const d = await fp.handle(browserRequest());
    const elapsed = Date.now() - started;
    expect(elapsed).toBeGreaterThanOrEqual(35); // tarpitMs 40 with timer slack
    expect(d.plan.kind).toBe("pass");
    expect(d.enforced).toBe(true);
    expect(d.plan.delayMs).toBe(40);
    fp.close();
  });

  it("sends the documented decide body shape", async () => {
    const { api, fp } = instance();
    await fp.handle(
      browserRequest({
        ip: "198.51.100.10",
        method: "POST",
        path: "/blog/post",
        headers: {
          "user-agent": "UA/1",
          accept: "text/html",
          "accept-language": "en",
          "x-fencepost-token": "tok_1",
        },
      })
    );
    const body = api.lastDecideBody() as Record<string, unknown>;
    expect(body.ip).toBe("198.51.100.10");
    expect(body.method).toBe("POST");
    expect(body.path).toBe("/blog/post");
    expect(body.ua).toBe("UA/1");
    expect(body.hdr).toEqual([
      ["accept", "text/html"],
      ["accept-language", "en"],
    ]);
    expect(body.ja4).toBeNull();
    expect(body.tok).toBe("tok_1");
    expect(typeof body.rid).toBe("string");
    expect((body.rid as string).length).toBe(26);
    fp.close();
  });
});

describe("core: monitor mode", () => {
  it("never enforces, even on block", async () => {
    const { fp } = instance(
      { decide: { verdict: "block", ttl: 30 } },
      { mode: "monitor" }
    );
    const d = await fp.handle(browserRequest());
    expect(d.verdict).toBe("block"); // recorded...
    expect(d.enforced).toBe(false); // ...but not enforced
    expect(d.plan.kind).toBe("pass");
    expect(d.plan.status).toBeUndefined();
    fp.close();
  });

  it("a server-pushed mode overrides the configured one", async () => {
    const { fp } = instance(
      { decide: { verdict: "block", ttl: 0, mode: "monitor" } },
      { mode: "enforce" }
    );
    const d = await fp.handle(browserRequest());
    expect(d.mode).toBe("monitor");
    expect(d.enforced).toBe(false);
    fp.close();
  });
});

describe("core: mode precedence (the decision API's mode wins)", () => {
  it("local monitor + server enforce => enforced (the dashboard flip works)", async () => {
    const { fp } = instance(
      { decide: { verdict: "block", ttl: 0, mode: "enforce" } },
      { mode: "monitor" }
    );
    const d = await fp.handle(browserRequest());
    expect(d.mode).toBe("enforce");
    expect(d.enforced).toBe(true);
    expect(d.plan.kind).toBe("respond");
    expect(d.plan.status).toBe(403);
    fp.close();
  });

  it("a cached server mode still wins over the local one", async () => {
    const { api, fp } = instance(
      { decide: { verdict: "block", ttl: 60, mode: "enforce" } },
      { mode: "monitor" }
    );
    await fp.handle(browserRequest());
    const d = await fp.handle(browserRequest());
    expect(d.source).toBe("cache");
    expect(d.mode).toBe("enforce");
    expect(d.plan.status).toBe(403);
    expect(api.decideCalls()).toBe(1);
    fp.close();
  });

  it("local enforce + server monitor => not enforced", async () => {
    const { fp } = instance(
      { decide: { verdict: "limit", ttl: 0, mode: "monitor" } },
      { mode: "enforce" }
    );
    const d = await fp.handle(browserRequest());
    expect(d.mode).toBe("monitor");
    expect(d.enforced).toBe(false);
    expect(d.plan.kind).toBe("pass");
    fp.close();
  });

  it("no server mode: the local mode applies (API decision without a mode)", async () => {
    const monitor = instance({ decide: { verdict: "block", ttl: 0 } }, { mode: "monitor" });
    const m = await monitor.fp.handle(browserRequest());
    expect(m.mode).toBe("monitor");
    expect(m.enforced).toBe(false);
    monitor.fp.close();

    const enforce = instance({ decide: { verdict: "block", ttl: 0 } }, { mode: "enforce" });
    const e = await enforce.fp.handle(browserRequest());
    expect(e.mode).toBe("enforce");
    expect(e.plan.status).toBe(403);
    enforce.fp.close();
  });

  it("no server mode: the local mode applies (fast-path)", async () => {
    const gptbot = browserRequest({
      ip: "20.15.241.7",
      headers: { "user-agent": "Mozilla/5.0 (compatible; GPTBot/1.0)" },
    });
    const monitor = instance({}, { mode: "monitor" });
    const m = await monitor.fp.handle(gptbot);
    expect(m.source).toBe("fastpath");
    expect(m.verdict).toBe("block");
    expect(m.mode).toBe("monitor");
    expect(m.enforced).toBe(false);
    expect(m.plan.kind).toBe("pass");
    monitor.fp.close();

    const enforce = instance({}, { mode: "enforce" });
    const e = await enforce.fp.handle(gptbot);
    expect(e.source).toBe("fastpath");
    expect(e.mode).toBe("enforce");
    expect(e.plan.status).toBe(403);
    enforce.fp.close();
  });

  it("no server mode: the local mode applies (fail-open)", async () => {
    const { fp } = instance({ decideStatus: 500 }, { mode: "monitor" });
    const d = await fp.handle(browserRequest());
    expect(d.source).toBe("error");
    expect(d.mode).toBe("monitor");
    expect(d.plan.kind).toBe("pass");
    fp.close();
  });

  it("an invalid mode falls back to monitor", async () => {
    const { fp } = instance(
      { decide: { verdict: "block", ttl: 0 } },
      { mode: "enforcing" as unknown as FencepostConfig["mode"] }
    );
    const d = await fp.handle(browserRequest());
    expect(d.mode).toBe("monitor");
    expect(d.enforced).toBe(false);
    expect(d.plan.kind).toBe("pass");
    fp.close();
  });

  it("an unknown server mode is ignored (local mode applies)", async () => {
    const { fp } = instance(
      { decide: { verdict: "block", ttl: 0, mode: "bogus" as "monitor" } },
      { mode: "monitor" }
    );
    const d = await fp.handle(browserRequest());
    expect(d.mode).toBe("monitor");
    expect(d.enforced).toBe(false);
    fp.close();
  });
});

describe("core: mode off (kill switch)", () => {
  it("does nothing: no network calls, no events, no headers", async () => {
    const { api, fp } = instance(
      { decide: { verdict: "block", ttl: 60, mode: "enforce" } },
      { mode: "off", flushIntervalMs: 1 }
    );
    const gptbot = browserRequest({
      ip: "20.15.241.7",
      headers: { "user-agent": "Mozilla/5.0 (compatible; GPTBot/1.0)" },
    });
    const d1 = await fp.handle(browserRequest());
    const d2 = await fp.handle(gptbot);
    for (const d of [d1, d2]) {
      expect(d.verdict).toBe("allow");
      expect(d.mode).toBe("off");
      expect(d.source).toBe("off");
      expect(d.enforced).toBe(false);
      expect(d.plan).toEqual({ kind: "pass", headers: {} });
    }
    await new Promise((r) => setTimeout(r, 10));
    fp.close();
    await new Promise((r) => setTimeout(r, 5));
    expect(api.calls).toHaveLength(0);
    expect(api.eventBodies()).toHaveLength(0);
  });

  it("accepts any casing", async () => {
    const { api, fp } = instance(
      {},
      { mode: " OFF " as unknown as FencepostConfig["mode"] }
    );
    const d = await fp.handle(browserRequest());
    expect(d.mode).toBe("off");
    expect(api.calls).toHaveLength(0);
    fp.close();
  });
});

describe("core: timeout and fail-open", () => {
  it(`aborts decide after ${DECIDE_TIMEOUT_MS} ms and allows (onError: allow)`, async () => {
    const { fp } = instance({ decide: hangingDecide(500) });
    const started = Date.now();
    const d = await fp.handle(browserRequest());
    expect(Date.now() - started).toBeLessThan(200);
    expect(d.verdict).toBe("allow");
    expect(d.source).toBe("error");
    expect(d.flagged).toBeUndefined();
    expect(d.plan.kind).toBe("pass");
    fp.close();
  });

  it("onError allow-flagged marks the decision and sets the header", async () => {
    const { fp } = instance(
      { decide: hangingDecide(500) },
      { onError: "allow-flagged" }
    );
    const d = await fp.handle(browserRequest());
    expect(d.verdict).toBe("allow");
    expect(d.flagged).toBe(true);
    expect(d.plan.headers["x-fencepost-flagged"]).toBe("1");
    fp.close();
  });

  it("allows when decide returns a server error", async () => {
    const { fp } = instance({ decideStatus: 500 });
    const d = await fp.handle(browserRequest());
    expect(d.verdict).toBe("allow");
    expect(d.source).toBe("error");
    fp.close();
  });

  it("never throws, even when fetch itself explodes synchronously", async () => {
    const fp = createFencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: (() => {
        throw new Error("boom");
      }) as unknown as typeof fetch,
    });
    const d = await fp.handle(browserRequest());
    expect(d.verdict).toBe("allow");
    fp.close();
  });
});

describe("core: verdict cache", () => {
  it("caches API verdicts per ip+ua for ttl seconds", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 60 } });
    const d1 = await fp.handle(browserRequest());
    const d2 = await fp.handle(browserRequest());
    expect(d1.source).toBe("api");
    expect(d2.source).toBe("cache");
    expect(d2.verdict).toBe("block");
    expect(api.decideCalls()).toBe(1);
    fp.close();
  });

  it("a different ip or ua misses the cache", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 60 } });
    await fp.handle(browserRequest());
    await fp.handle(browserRequest({ ip: "198.51.100.11" }));
    expect(api.decideCalls()).toBe(2);
    fp.close();
  });

  it("never reuses a verdict across routes or methods", async () => {
    const verdicts: Record<string, string> = { "/": "allow", "/blog/post": "block" };
    const { api, fp } = instance({
      decide: (init) => {
        const body = JSON.parse(String(init.body)) as { path: string };
        return new Response(
          JSON.stringify({ verdict: verdicts[body.path] ?? "allow", ttl: 60, mode: "enforce" }),
          { headers: { "content-type": "application/json" } }
        );
      },
    });
    const home = await fp.handle(browserRequest({ path: "/" }));
    const blog = await fp.handle(browserRequest({ path: "/blog/post" }));
    expect(home.verdict).toBe("allow");
    expect(blog.verdict).toBe("block");
    expect(blog.source).toBe("api");
    const post = await fp.handle(browserRequest({ path: "/blog/post", method: "POST" }));
    expect(post.source).toBe("api");
    expect(api.decideCalls()).toBe(3);
    fp.close();
  });

  it("the query and the path's spelling share one entry", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 60 } });
    await fp.handle(browserRequest({ path: "/blog/post?a=1" }));
    const d = await fp.handle(browserRequest({ path: "/%62log//post?b=2" }));
    expect(d.source).toBe("cache");
    expect(api.decideCalls()).toBe(1);
    fp.close();
  });

  it("does not cache when ttl is 0", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 0 } });
    await fp.handle(browserRequest());
    await fp.handle(browserRequest());
    expect(api.decideCalls()).toBe(2);
    fp.close();
  });
});

describe("core: fast path", () => {
  it("verified GPTBot gets a local verdict with no decide call", async () => {
    const { api, fp } = instance();
    const d = await fp.handle(
      browserRequest({
        ip: "20.15.241.7",
        headers: { "user-agent": "Mozilla/5.0 (compatible; GPTBot/1.0)" },
      })
    );
    expect(d.source).toBe("fastpath");
    expect(d.verdict).toBe("block");
    expect(d.family).toBe("openai:gptbot");
    expect(api.decideCalls()).toBe(0);
    fp.close();
  });

  it("an impersonator falls through to the API", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 0 } });
    const d = await fp.handle(
      browserRequest({
        ip: "1.2.3.4",
        headers: { "user-agent": "Mozilla/5.0 (compatible; GPTBot/1.0)" },
      })
    );
    expect(d.source).toBe("api");
    expect(api.decideCalls()).toBe(1);
    fp.close();
  });

  it("raw tools are handled locally", async () => {
    const { api, fp } = instance();
    const d = await fp.handle(
      browserRequest({ headers: { "user-agent": "curl/8.4.0" } })
    );
    expect(d.source).toBe("fastpath");
    expect(d.verdict).toBe("block");
    expect(api.decideCalls()).toBe(0);
    fp.close();
  });
});

describe("core: routes", () => {
  it("non-matching routes bypass all processing (no license, no decide, no events)", async () => {
    const { api, fp } = instance({}, { routes: ["/blog/:path*"] });
    const d = await fp.handle(browserRequest({ path: "/admin/panel" }));
    expect(d.verdict).toBe("allow");
    expect(d.source).toBe("bypass");
    expect(api.decideCalls()).toBe(0);
    fp.close();
  });

  it("matching routes are processed", async () => {
    const { api, fp } = instance(
      { decide: { verdict: "block", ttl: 0 } },
      { routes: ["/blog/:path*"] }
    );
    const d = await fp.handle(browserRequest({ path: "/blog/post" }));
    expect(d.source).toBe("api");
    expect(api.decideCalls()).toBe(1);
    fp.close();
  });
});

describe("core: license no-op states", () => {
  it("402 license makes handle a pass-through no-op", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      const { api, fp } = instance({ licenseStatus: 402 });
      const d1 = await fp.handle(browserRequest());
      const d2 = await fp.handle(browserRequest());
      expect(d1.verdict).toBe("allow");
      expect(d1.source).toBe("noop");
      expect(d1.enforced).toBe(false);
      expect(d2.source).toBe("noop");
      expect(api.decideCalls()).toBe(0);
      expect(warn).toHaveBeenCalledTimes(1); // warn once per hour
      fp.close();
    } finally {
      warn.mockRestore();
    }
  });

  it("missing key => warn-once no-op, requests pass through", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      const fp = createFencepost({ key: undefined });
      const d1 = await fp.handle(browserRequest());
      const d2 = await fp.handle(browserRequest());
      expect(d1.verdict).toBe("allow");
      expect(d1.source).toBe("noop");
      expect(d2.source).toBe("noop");
      expect(warn).toHaveBeenCalledTimes(1);
      fp.close();
    } finally {
      warn.mockRestore();
    }
  });

  it("unreachable license API on boot fails open", async () => {
    const failing = (async () => {
      throw new Error("down");
    }) as unknown as typeof fetch;
    const fp = createFencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: failing,
      readyTimeoutMs: 20,
    });
    const d = await fp.handle(browserRequest());
    expect(d.verdict).toBe("allow");
    expect(d.source).toBe("noop");
    fp.close();
  });
  it("a hanging license API costs one ready timeout in total, not one per request", async () => {
    const hanging = ((_url: string, init?: RequestInit) =>
      new Promise((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => reject(new Error("aborted")));
      })) as unknown as typeof fetch;
    const fp = createFencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: hanging,
      readyTimeoutMs: 40,
    });
    const started = Date.now();
    const first = await fp.handle(browserRequest());
    expect(first.source).toBe("noop");
    const waited = Date.now() - started;
    expect(waited).toBeLessThan(200);
    const t = Date.now();
    for (let i = 0; i < 5; i++) {
      expect((await fp.handle(browserRequest())).source).toBe("noop");
    }
    expect(Date.now() - t).toBeLessThan(20);
    fp.close();
  });
});

describe("core: event reporting", () => {
  it("reports non-allow decisions to /v1/events on flush", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 0 } });
    await fp.handle(browserRequest());
    fp.close(); // close flushes
    await new Promise((r) => setTimeout(r, 5));
    const bodies = api.eventBodies() as { events: Record<string, unknown>[] }[];
    expect(bodies).toHaveLength(1);
    expect(bodies[0]?.events[0]?.verdict).toBe("block");
    expect(bodies[0]?.events[0]?.ip).toBe("198.51.100.10");
    expect(bodies[0]?.events[0]?.sample_rate).toBe(1);
    expect(bodies[0]?.events[0]?.referer_host).toBe("");
  });

  it("reports whether the family was verified", async () => {
    // Without the field every Node row read verified=0 in analytics.
    const { api, fp } = instance({
      decide: { verdict: "block", ttl: 0, family: "openai:gptbot", verified: true },
    });
    await fp.handle(browserRequest());
    fp.close();
    await new Promise((r) => setTimeout(r, 5));
    const bodies = api.eventBodies() as { events: Record<string, unknown>[] }[];
    expect(bodies[0]?.events[0]?.verified).toBe(true);
  });

  it("reports only the cross-site Referer host, never the URL", async () => {
    const { api, fp } = instance({ decide: { verdict: "block", ttl: 0 } });
    await fp.handle(
      browserRequest({
        headers: {
          "user-agent": "Mozilla/5.0 (Macintosh) Safari/605.1",
          host: "shop.test",
          referer: "https://www.chatgpt.com/c/abc?secret=1",
        },
      })
    );
    fp.close();
    await new Promise((r) => setTimeout(r, 5));
    const bodies = api.eventBodies() as { events: Record<string, unknown>[] }[];
    expect(bodies[0]?.events[0]?.referer_host).toBe("chatgpt.com");
    expect(JSON.stringify(bodies)).not.toContain("secret");
  });

  it("does not report bypassed requests", async () => {
    const { api, fp } = instance({}, { routes: ["/blog/:path*"] });
    await fp.handle(browserRequest({ path: "/other" }));
    fp.close();
    await new Promise((r) => setTimeout(r, 5));
    expect(api.eventBodies()).toHaveLength(0);
  });
});

describe("core: normalised paths", () => {
  it("sends the normalised path and filters routes on it", async () => {
    const { api, fp } = instance({ decide: { verdict: "allow", ttl: 0 } }, { routes: ["/blog/:path*"] });
    for (const path of ["/%62log/x", "/BLOG/x", "//blog//x", "/a/../blog/x"]) {
      const d = await fp.handle(browserRequest({ path }));
      expect(d.source).toBe("api");
      expect((api.lastDecideBody() as { path: string }).path).toMatch(/^\/(blog|BLOG)\/x$/);
    }
    expect((await fp.handle(browserRequest({ path: "/blog%2Fx" }))).source).toBe("bypass");
    fp.close();
  });

  it("derives the path from an origin-form url without reading // as a host", async () => {
    const { api, fp } = instance({ decide: { verdict: "allow", ttl: 0 } });
    await fp.handle({ ...browserRequest(), path: undefined, url: "//evil.com/blog/x?q=1" });
    expect((api.lastDecideBody() as { path: string }).path).toBe("/evil.com/blog/x");
    fp.close();
  });

  it("a signed request keeps the exact path its signature covers", async () => {
    const { api, fp } = instance({ decide: { verdict: "allow", ttl: 0 } });
    await fp.handle(
      browserRequest({
        path: "/caf%C3%A9//x?q=1",
        headers: {
          "user-agent": "Bot/1.0",
          host: "example.com",
          "signature-input": 'sig1=("@authority");created=1',
          signature: "sig1=:AAAA:",
        },
      })
    );
    expect((api.lastDecideBody() as { path: string }).path).toBe("/caf%C3%A9//x?q=1");
    fp.close();
  });
});
