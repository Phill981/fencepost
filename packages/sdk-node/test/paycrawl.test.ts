import { describe, expect, it } from "vitest";
import { createFencepost } from "../src/core.js";
import { fencepost } from "../src/next.js";
import {
  MAX_DECIDE_BODY_BYTES,
  safeDecideBody,
  safeDecideHeaders,
} from "../src/paycrawl.js";
import type { DecideResponse, FencepostConfig, IncomingRequestLike } from "../src/types.js";
import { makeApi, type MockApiOptions } from "./helpers.js";

const BODY_402 =
  "Payment required (Fencepost pay-per-crawl, beta).\nRetry with crawler-max-price.\n";

const PAYMENT_REQUIRED: DecideResponse = {
  verdict: "block",
  status: 402,
  ttl: 0,
  mode: "enforce",
  family: "openai:gptbot",
  verified: true,
  reason: "policy;charge:payment_required",
  headers: { "crawler-price": "USD 0.002" },
  body: BODY_402,
  charge: { outcome: "payment_required", price_usd: 0.002, currency: "USD", beta: true },
};

const CHARGED: DecideResponse = {
  verdict: "allow",
  status: 200,
  ttl: 0,
  mode: "enforce",
  family: "openai:gptbot",
  verified: true,
  charged: true,
  headers: { "crawler-charged": "USD 0.002" },
  charge: { outcome: "charged", price_usd: 0.002, currency: "USD", offer_usd: 0.01, beta: true },
};

function instance(apiOpts: MockApiOptions = {}, config: Partial<FencepostConfig> = {}) {
  const api = makeApi(apiOpts);
  const fp = createFencepost({
    key: "sk_test",
    apiUrl: "https://api.test",
    mode: "enforce",
    fetchImpl: api.fetch,
    ...config,
  });
  return { api, fp };
}

// GPTBot from outside the test tables' ranges: never decided by the fast path.
function crawler(extra: Record<string, string> = {}): IncomingRequestLike {
  return {
    ip: "203.0.113.5",
    method: "GET",
    path: "/blog/x",
    headers: { "user-agent": "Mozilla/5.0; compatible; GPTBot/1.2", ...extra },
  };
}

async function events(api: ReturnType<typeof makeApi>) {
  await new Promise((r) => setTimeout(r, 5));
  return (api.eventBodies() as { events: Record<string, unknown>[] }[]).flatMap(
    (b) => b.events
  );
}

describe("pay-per-crawl: request headers", () => {
  it("forwards crawler-max-price and crawler-exact-price verbatim in hdr", async () => {
    const { api, fp } = instance({ decide: CHARGED });
    await fp.handle(crawler({ "crawler-max-price": "USD 0.01" }));
    await fp.handle(crawler({ "crawler-exact-price": "USD 0.002" }));
    const bodies = api.calls
      .filter((c) => c.url.includes("/v1/decide"))
      .map((c) => JSON.parse(String(c.init?.body)) as { hdr: [string, string][] });
    expect(bodies[0]?.hdr).toContainEqual(["crawler-max-price", "USD 0.01"]);
    expect(bodies[1]?.hdr).toContainEqual(["crawler-exact-price", "USD 0.002"]);
    fp.close();
  });
});

describe("pay-per-crawl: enforcement", () => {
  it("a 402 decision responds 402 with crawler-price and decide's body", async () => {
    const { fp } = instance({ decide: PAYMENT_REQUIRED });
    const d = await fp.handle(crawler());
    expect(d.plan.kind).toBe("respond");
    expect(d.plan.status).toBe(402);
    expect(d.plan.headers["crawler-price"]).toBe("USD 0.002");
    expect(d.plan.headers["x-fencepost-request-id"]).toBe(d.requestId);
    expect(d.plan.body?.startsWith(BODY_402)).toBe(true);
    expect(d.plan.body).toContain(d.requestId);
    expect(d.charged).toBe(false);
    fp.close();
  });

  it("a charged allow passes through with crawler-charged added", async () => {
    const { fp } = instance({ decide: CHARGED });
    const d = await fp.handle(crawler({ "crawler-max-price": "USD 0.01" }));
    expect(d.verdict).toBe("allow");
    expect(d.plan.kind).toBe("pass");
    expect(d.plan.headers["crawler-charged"]).toBe("USD 0.002");
    expect(d.plan.headers["x-fencepost-request-id"]).toBe(d.requestId);
    expect(d.charged).toBe(true);
    fp.close();
  });

  it("drops disallowed header names and unsafe values", async () => {
    const { fp } = instance({
      decide: {
        ...PAYMENT_REQUIRED,
        headers: {
          "crawler-price": "USD 0.002",
          "Set-Cookie": "session=evil",
          location: "https://evil.test",
          "content-type": "text/html",
          "x-fencepost-request-id": "spoofed",
          "crawler-x\r\nset-cookie": "a=b",
          "crawler-error": "Bad\r\nSet-Cookie: a=b",
          "crawler-note": "x".repeat(300),
        },
      },
    });
    const d = await fp.handle(crawler());
    const names = Object.keys(d.plan.headers).sort();
    expect(names).toEqual(["content-type", "crawler-price", "x-fencepost-request-id"]);
    expect(d.plan.headers["content-type"]).toBe("text/plain; charset=utf-8");
    expect(d.plan.headers["x-fencepost-request-id"]).toBe(d.requestId);
    fp.close();
  });

  it("falls back to the default text when decide's body is too long", async () => {
    const { fp } = instance({
      decide: { ...PAYMENT_REQUIRED, body: "x".repeat(MAX_DECIDE_BODY_BYTES + 1) },
    });
    const d = await fp.handle(crawler());
    expect(d.plan.status).toBe(402);
    expect(d.plan.body).toBe(`Access denied. (fencepost request ${d.requestId})\n`);
    fp.close();
  });

  it("never caches a charge decision (ttl 0, and not even with a ttl)", async () => {
    const { api, fp } = instance({ decide: PAYMENT_REQUIRED });
    await fp.handle(crawler());
    await fp.handle(crawler());
    expect(api.decideCalls()).toBe(2);
    fp.close();

    const withTtl = instance({ decide: { ...CHARGED, ttl: 60 } });
    await withTtl.fp.handle(crawler());
    await withTtl.fp.handle(crawler());
    expect(withTtl.api.decideCalls()).toBe(2);
    withTtl.fp.close();
  });

  it("monitor mode never adds the headers or the body", async () => {
    const { fp } = instance({ decide: { ...PAYMENT_REQUIRED, mode: "monitor", status: 200 } });
    const d = await fp.handle(crawler());
    expect(d.enforced).toBe(false);
    expect(d.plan.kind).toBe("pass");
    expect(Object.keys(d.plan.headers)).toEqual(["x-fencepost-request-id"]);
    expect(d.plan.body).toBeUndefined();
    fp.close();
  });

  it("an ordinary block keeps the default body and no crawler headers", async () => {
    const { fp } = instance({ decide: { verdict: "block", ttl: 0 } });
    const d = await fp.handle(crawler());
    expect(d.plan.status).toBe(403);
    expect(d.plan.body).toBe(`Access denied. (fencepost request ${d.requestId})\n`);
    expect(Object.keys(d.plan.headers).some((h) => h.startsWith("crawler-"))).toBe(false);
    expect(d.charged).toBeUndefined();
    fp.close();
  });
});

describe("pay-per-crawl: events", () => {
  it("reports charged: true on a charged allow, unsampled", async () => {
    const { api, fp } = instance({ decide: CHARGED });
    for (let i = 0; i < 3; i++) await fp.handle(crawler({ "crawler-max-price": "USD 0.01" }));
    fp.close();
    const rows = await events(api);
    expect(rows).toHaveLength(3);
    for (const row of rows) {
      expect(row.charged).toBe(true);
      expect(row.sample_rate).toBe(1);
    }
  });

  it("reports charged: false on a payment demand, and omits it otherwise", async () => {
    const { api, fp } = instance({
      decide: (init) => {
        const hdr = (JSON.parse(String(init.body)) as { hdr: [string, string][] }).hdr;
        const paid = hdr.some(([n]) => n === "crawler-max-price");
        const body = paid ? PAYMENT_REQUIRED : { verdict: "block", ttl: 0 };
        return new Response(JSON.stringify(body), { status: 200 });
      },
    });
    await fp.handle(crawler({ "crawler-max-price": "USD 0.0001" }));
    await fp.handle(crawler());
    fp.close();
    const rows = await events(api);
    expect(rows[0]?.charged).toBe(false);
    expect("charged" in (rows[1] ?? {})).toBe(false);
  });
});

describe("pay-per-crawl: Next.js wrapper", () => {
  function nextRequest(extra: Record<string, string> = {}) {
    return {
      url: "https://example.com/blog/x",
      method: "GET",
      nextUrl: { pathname: "/blog/x" },
      ip: "203.0.113.5",
      headers: new Headers({ "user-agent": "GPTBot/1.2", ...extra }),
    };
  }

  it("a 402 returns crawler-price and decide's body", async () => {
    const api = makeApi({ decide: PAYMENT_REQUIRED });
    const mw = fencepost({ key: "sk_test", apiUrl: "https://api.test", fetchImpl: api.fetch });
    const res = await mw(nextRequest());
    expect(res?.status).toBe(402);
    expect(res?.headers.get("crawler-price")).toBe("USD 0.002");
    expect(await res?.text()).toContain("Payment required");
  });

  it("a charged allow continues with crawler-charged (NextResponse.next shape)", async () => {
    const api = makeApi({ decide: CHARGED });
    const mw = fencepost({ key: "sk_test", apiUrl: "https://api.test", fetchImpl: api.fetch });
    const res = await mw(nextRequest({ "crawler-max-price": "USD 0.01" }));
    expect(res?.headers.get("x-middleware-next")).toBe("1");
    expect(res?.headers.get("crawler-charged")).toBe("USD 0.002");
  });
});

describe("pay-per-crawl: sanitisers", () => {
  it("allowlists crawler-* names and printable values", () => {
    expect(
      safeDecideHeaders({
        "Crawler-Price": "USD 0.01",
        "set-cookie": "a=b",
        "crawler-": "x",
        "crawler-a b": "x",
        "crawler-ok": "café",
        "crawler-nul": "a\u0000b",
        "crawler-lf": "a\nb",
        "crawler-num": 5,
      })
    ).toEqual({ "crawler-price": "USD 0.01" });
    expect(safeDecideHeaders(null)).toEqual({});
    expect(safeDecideHeaders(["crawler-price", "x"])).toEqual({});
  });

  it("caps headers at 8", () => {
    const many: Record<string, string> = {};
    for (let i = 0; i < 20; i++) many[`crawler-h${i}`] = "v";
    expect(Object.keys(safeDecideHeaders(many))).toHaveLength(8);
  });

  it("caps the body by UTF-8 bytes", () => {
    expect(safeDecideBody("x".repeat(MAX_DECIDE_BODY_BYTES))).toHaveLength(MAX_DECIDE_BODY_BYTES);
    expect(safeDecideBody("é".repeat(MAX_DECIDE_BODY_BYTES / 2 + 1))).toBeNull();
    expect(safeDecideBody("")).toBeNull();
    expect(safeDecideBody(42)).toBeNull();
    expect(safeDecideBody("a\u0000b")).toBeNull();
  });
});
