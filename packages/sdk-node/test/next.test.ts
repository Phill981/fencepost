import { describe, expect, it } from "vitest";
import { fencepost } from "../src/next.js";
import { makeApi } from "./helpers.js";

function nextRequest(opts: {
  path: string;
  ua?: string;
  ip?: string;
  headers?: Record<string, string>;
}) {
  return {
    url: `https://example.com${opts.path}`,
    method: "GET",
    nextUrl: { pathname: opts.path },
    ip: opts.ip,
    headers: new Headers({
      "user-agent": opts.ua ?? "Mozilla/5.0 Safari/605.1",
      ...opts.headers,
    }),
  };
}

describe("next wrapper", () => {
  it("returns undefined (continue) for allowed requests", async () => {
    const api = makeApi({ decide: { verdict: "allow", ttl: 0 } });
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "enforce",
      fetchImpl: api.fetch,
    });
    const res = await middleware(nextRequest({ path: "/blog/a", ip: "1.2.3.4" }));
    expect(res).toBeUndefined();
    expect(api.decideCalls()).toBe(1);
  });

  it("returns a 403 Response with the request id for blocked requests", async () => {
    const api = makeApi({ decide: { verdict: "block", ttl: 0 } });
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "enforce",
      fetchImpl: api.fetch,
    });
    const res = await middleware(nextRequest({ path: "/blog/a", ip: "1.2.3.4" }));
    expect(res).toBeInstanceOf(Response);
    expect(res?.status).toBe(403);
    const rid = res?.headers.get("x-fencepost-request-id");
    expect(rid).toBeTruthy();
    expect(await res?.text()).toContain(rid);
  });

  it("returns a 429 with Retry-After for limited requests", async () => {
    const api = makeApi({ decide: { verdict: "limit", ttl: 42 } });
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "enforce",
      fetchImpl: api.fetch,
    });
    const res = await middleware(nextRequest({ path: "/x", ip: "1.2.3.4" }));
    expect(res?.status).toBe(429);
    expect(res?.headers.get("retry-after")).toBe("42");
  });

  it("mode off calls next untouched with zero network calls", async () => {
    const api = makeApi({ decide: { verdict: "block", ttl: 0, mode: "enforce" } });
    const seen: string[] = [];
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "off",
      fetchImpl: api.fetch,
      onDecision: (d) => seen.push(d.mode),
    });
    const res = await middleware(nextRequest({ path: "/x", ip: "1.2.3.4", ua: "curl/8" }));
    expect(res).toBeUndefined();
    expect(api.calls).toHaveLength(0);
    expect(seen).toEqual(["off"]);
  });

  it("enforces when the dashboard says enforce, even with mode monitor", async () => {
    const api = makeApi({ decide: { verdict: "block", ttl: 0, mode: "enforce" } });
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "monitor",
      fetchImpl: api.fetch,
    });
    const res = await middleware(nextRequest({ path: "/x", ip: "1.2.3.4" }));
    expect(res?.status).toBe(403);
  });

  it("never blocks in monitor mode", async () => {
    const api = makeApi({ decide: { verdict: "block", ttl: 0 } });
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "monitor",
      fetchImpl: api.fetch,
    });
    const res = await middleware(nextRequest({ path: "/x", ip: "1.2.3.4" }));
    expect(res).toBeUndefined();
  });

  it("skips non-matching routes entirely", async () => {
    const api = makeApi({ decide: { verdict: "block", ttl: 0 } });
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "enforce",
      routes: ["/blog/:path*"],
      fetchImpl: api.fetch,
    });
    const res = await middleware(nextRequest({ path: "/admin", ip: "1.2.3.4" }));
    expect(res).toBeUndefined();
    expect(api.decideCalls()).toBe(0);
  });

  it("derives the client ip from x-forwarded-for when request.ip is absent", async () => {
    const api = makeApi({ decide: { verdict: "allow", ttl: 0 } });
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "enforce",
      fetchImpl: api.fetch,
    });
    await middleware(
      nextRequest({
        path: "/x",
        headers: { "x-forwarded-for": "203.0.113.5, 10.0.0.1" },
      })
    );
    const body = api.lastDecideBody() as { ip: string };
    expect(body.ip).toBe("203.0.113.5");
  });

  it("invokes onDecision and swallows its errors", async () => {
    const api = makeApi({ decide: { verdict: "allow", ttl: 0 } });
    let seen: string | null = null;
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      mode: "enforce",
      fetchImpl: api.fetch,
      onDecision: (d) => {
        seen = d.verdict;
        throw new Error("customer hook error");
      },
    });
    const res = await middleware(nextRequest({ path: "/x", ip: "1.2.3.4" }));
    expect(res).toBeUndefined();
    expect(seen).toBe("allow");
  });
});

describe("next wrapper status", () => {
  it("exposes status() and close() and hands onDecision the request facts", async () => {
    const api = makeApi({ decide: { verdict: "allow", ttl: 0 } });
    const seen: string[] = [];
    const middleware = fencepost({
      key: "sk_test",
      apiUrl: "https://api.test",
      fetchImpl: api.fetch,
      onDecision: (d, c) => seen.push(`${d.source} ${c.path} ${c.ua}`),
    });
    await middleware(nextRequest({ path: "/blog/a", ip: "1.2.3.4", ua: "Mozilla/5.0 Safari/605.1" }));
    expect(seen).toEqual(["api /blog/a Mozilla/5.0 Safari/605.1"]);
    const s = middleware.status();
    expect(s.license.state).toBe("ok");
    expect(s.decide.calls).toBe(1);
    middleware.close();
  });
});
