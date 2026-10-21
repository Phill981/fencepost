import { afterEach, describe, expect, it, vi } from "vitest";
import { makeJwt } from "./helpers.js";

interface WorkerModule {
  default: {
    fetch(request: Request, env: Record<string, string>, ctx: { waitUntil(p: Promise<unknown>): void }): Promise<Response>;
  };
}

async function loadWorker(): Promise<WorkerModule> {
  vi.resetModules();
  return (await import("../templates/cloudflare-worker/worker.js")) as unknown as WorkerModule;
}

const ctx = { waitUntil: () => undefined };
const env = { FENCEPOST_KEY: "fp_test_x", FENCEPOST_API_URL: "https://api.test", FENCEPOST_MODE: "enforce" };

function stubFetch(handlers: { license: (signal?: AbortSignal | null) => Promise<Response> }) {
  const decideBodies: Array<Record<string, unknown>> = [];
  const fetchMock = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    if (url.startsWith("https://api.test/v1/license")) return handlers.license(init?.signal);
    if (url.startsWith("https://api.test/v1/decide")) {
      decideBodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
      return new Response(JSON.stringify({ verdict: "allow", ttl: 60 }), {
        headers: { "content-type": "application/json" },
      });
    }
    if (url.startsWith("https://api.test/")) return new Response(null, { status: 202 });
    return new Response("origin");
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, decideBodies };
}

function licenseOk(): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify({ jwt: makeJwt() }), { headers: { "content-type": "application/json" } })
  );
}

describe("Cloudflare Worker template", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("a hanging license API costs the first request at most the ready budget", async () => {
    stubFetch({
      license: (signal) =>
        new Promise<Response>((_, reject) => {
          signal?.addEventListener("abort", () => reject(new Error("aborted")));
        }),
    });
    const worker = await loadWorker();
    const started = Date.now();
    const res = await worker.default.fetch(new Request("https://site.test/a"), env, ctx);
    expect(await res.text()).toBe("origin");
    expect(Date.now() - started).toBeLessThan(1500);
    // The next request does not wait again.
    const again = Date.now();
    await worker.default.fetch(new Request("https://site.test/b"), env, ctx);
    expect(Date.now() - again).toBeLessThan(100);
  });

  it("the license fetch is aborted after its timeout", async () => {
    vi.useFakeTimers();
    let aborted = false;
    stubFetch({
      license: (signal) =>
        new Promise<Response>((_, reject) => {
          signal?.addEventListener("abort", () => {
            aborted = true;
            reject(new Error("aborted"));
          });
        }),
    });
    const worker = await loadWorker();
    const pending = worker.default.fetch(new Request("https://site.test/a"), env, ctx);
    await vi.advanceTimersByTimeAsync(6000);
    await pending;
    expect(aborted).toBe(true);
  });

  it("sends the normalised path and filters routes on it", async () => {
    const { decideBodies } = stubFetch({ license: licenseOk });
    const worker = await loadWorker();
    const routed = { ...env, FENCEPOST_ROUTES: "/blog/*" };
    await worker.default.fetch(new Request("https://site.test/%62log//x?q=1"), routed, ctx);
    await worker.default.fetch(new Request("https://site.test/BLOG/y"), routed, ctx);
    await worker.default.fetch(new Request("https://site.test/blog%2Fz"), routed, ctx);
    expect(decideBodies.map((b) => b.path)).toEqual(["/blog/x", "/BLOG/y"]);
  });
});
