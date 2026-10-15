import http2 from "node:http2";
import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it } from "vitest";
import { createFencepost } from "../src/core.js";
import { captureNativeH2, cleanH2Header, DEFAULT_H2_HEADER, h2Fingerprint } from "../src/h2.js";
import type { FencepostConfig, IncomingRequestLike } from "../src/types.js";
import { makeApi } from "./helpers.js";

const CHROME = "1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p";
const CHROME_UA =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36";

function instance(config: Partial<FencepostConfig> = {}) {
  const api = makeApi();
  const fp = createFencepost({
    key: "sk_test",
    apiUrl: "https://api.test",
    mode: "enforce",
    fetchImpl: api.fetch,
    ...config,
  });
  return { api, fp };
}

function req(headers: Record<string, string>, extra: Partial<IncomingRequestLike> = {}): IncomingRequestLike {
  return {
    ip: "198.51.100.10",
    method: "GET",
    path: "/blog/post",
    headers: { "user-agent": CHROME_UA, accept: "text/html", ...headers },
    ...extra,
  };
}

const decideH2 = (api: ReturnType<typeof makeApi>) =>
  (api.lastDecideBody() as Record<string, unknown> | null)?.h2;

describe("h2: proxy header", () => {
  it("normalises and shape-checks a forwarded fingerprint", () => {
    expect(cleanH2Header(` ${CHROME.toUpperCase()} `)).toBe(CHROME);
    expect(cleanH2Header("2:0;3:100|*|*|m,s,a,p")).toBe("2:0;3:100|*|*|m,s,a,p");
    expect(cleanH2Header("|0|0|m,a,s,p")).toBe("|0|0|m,a,s,p");
    for (const bad of [null, undefined, "", "garbage", "1:1|0|0", "1:1|0|0|x", "<script>|0|0|m", `${"1:1;".repeat(300)}|0|0|m`]) {
      expect(cleanH2Header(bad as string)).toBeNull();
    }
  });

  it("forwards x-h2-fingerprint by default", async () => {
    const { api, fp } = instance();
    await fp.handle(req({ [DEFAULT_H2_HEADER]: CHROME, "x-forwarded-for": "203.0.113.9" }));
    expect(decideH2(api)).toBe(CHROME);
    fp.close();
  });

  it("uses a configured header name", async () => {
    const { api, fp } = instance({ h2: { header: "CF-H2-FP" } });
    await fp.handle(req({ "cf-h2-fp": CHROME, [DEFAULT_H2_HEADER]: "ignored|0|0|m" }));
    expect(decideH2(api)).toBe(CHROME);
    fp.close();
  });

  it("omits h2 when absent, malformed or disabled", async () => {
    for (const [headers, config] of [
      [{}, {}],
      [{ [DEFAULT_H2_HEADER]: "not a fingerprint" }, {}],
      [{ [DEFAULT_H2_HEADER]: CHROME }, { h2: { header: false } }],
    ] as const) {
      const { api, fp } = instance(config as Partial<FencepostConfig>);
      await fp.handle(req(headers as Record<string, string>));
      const body = api.lastDecideBody() as Record<string, unknown>;
      expect("h2" in body).toBe(false);
      fp.close();
    }
  });
});

describe("h2: native capture (unit)", () => {
  const stream = (remoteSettings: unknown) => ({ session: { remoteSettings } });

  it("maps remoteSettings to a partial fingerprint, dropping defaults", () => {
    const fp = captureNativeH2({
      stream: stream({
        headerTableSize: 65536, enablePush: false, initialWindowSize: 6291456, maxFrameSize: 16384,
        maxConcurrentStreams: 4294967295, maxHeaderListSize: 262144, maxHeaderSize: 262144,
        enableConnectProtocol: false,
      }),
      rawHeaders: [":method", "GET", ":authority", "x", ":scheme", "https", ":path", "/", "user-agent", "UA"],
    });
    expect(fp).toBe("1:65536;2:0;4:6291456;6:262144|*|*|m,a,s,p");
  });

  it("falls back to the headers object order", () => {
    expect(
      captureNativeH2({
        stream: stream({ enablePush: false, maxConcurrentStreams: 100, initialWindowSize: 10485760 }),
        headers: { ":method": "GET", ":scheme": "http", ":authority": "x", ":path": "/" },
      })
    ).toBe("2:0;3:100;4:10485760|*|*|m,s,a,p");
  });

  it("returns null when not http2 or anything is odd (fail-open)", () => {
    expect(captureNativeH2({})).toBeNull();
    expect(captureNativeH2({ stream: {} })).toBeNull();
    expect(captureNativeH2({ stream: stream({ enablePush: false }), rawHeaders: ["user-agent", "x"] })).toBeNull();
    const hostile = {
      get stream(): unknown {
        throw new Error("boom");
      },
    };
    expect(captureNativeH2(hostile)).toBeNull();
    expect(h2Fingerprint(hostile, () => null, undefined)).toBeNull();
    expect(h2Fingerprint({}, () => { throw new Error("boom"); }, undefined)).toBeNull();
  });

  it("prefers native capture unless behind a proxy (auto)", () => {
    const r = {
      stream: stream({ enablePush: false, maxConcurrentStreams: 100 }),
      rawHeaders: [":method", "GET", ":path", "/"],
    };
    const native = "2:0;3:100|*|*|m,p";
    const headers = (h: Record<string, string>) => (n: string) => h[n] ?? null;
    expect(h2Fingerprint(r, headers({ [DEFAULT_H2_HEADER]: CHROME }), undefined)).toBe(native);
    expect(h2Fingerprint(r, headers({ [DEFAULT_H2_HEADER]: CHROME, via: "1.1 proxy" }), undefined)).toBe(CHROME);
    expect(h2Fingerprint(r, headers({ via: "1.1 proxy" }), { native: "always" })).toBe(native);
    expect(h2Fingerprint(r, headers({ [DEFAULT_H2_HEADER]: CHROME }), { native: "off" })).toBe(CHROME);
    expect(h2Fingerprint(r, headers({}), { native: "off" })).toBeNull();
  });

  it("handle() still resolves when the capture throws", async () => {
    const { fp } = instance();
    const hostile = req({}) as IncomingRequestLike & Record<string, unknown>;
    Object.defineProperty(hostile, "stream", {
      get() {
        throw new Error("boom");
      },
    });
    const d = await fp.handle(hostile);
    expect(d.verdict).toBe("allow");
    fp.close();
  });
});

describe("h2: native capture over a real node:http2 server", () => {
  let server: http2.Http2Server | undefined;
  afterEach(() => {
    server?.close();
    server = undefined;
  });

  async function roundTrip(
    clientSettings: http2.Settings,
    headers: http2.OutgoingHttpHeaders
  ): Promise<{ native: string | null; decideH2: unknown }> {
    const { api, fp } = instance();
    let native: string | null = null;
    server = http2.createServer(async (r, res) => {
      native = captureNativeH2(r);
      const d = await fp.handle({
        ip: r.socket.remoteAddress ?? null,
        method: r.method,
        path: r.url,
        headers: r.headers as Record<string, string>,
        stream: r.stream,
        rawHeaders: r.rawHeaders,
      });
      res.writeHead(200, d.plan.headers);
      res.end("ok");
    });
    await new Promise<void>((resolve) => server!.listen(0, "127.0.0.1", resolve));
    const { port } = server.address() as AddressInfo;
    const client = http2.connect(`http://127.0.0.1:${port}`, { settings: clientSettings });
    try {
      await new Promise<void>((resolve, reject) => {
        const s = client.request(headers);
        s.on("response", () => undefined);
        s.on("data", () => undefined);
        s.on("end", resolve);
        s.on("error", reject);
        s.end();
      });
    } finally {
      client.close();
      fp.close();
    }
    return { native, decideH2: decideH2(api) };
  }

  it("captures Chrome-like settings and pseudo-header order", async () => {
    const out = await roundTrip(
      { headerTableSize: 65536, enablePush: false, initialWindowSize: 6291456, maxHeaderListSize: 262144 },
      { ":method": "GET", ":authority": "localhost", ":scheme": "http", ":path": "/blog/post", "user-agent": CHROME_UA }
    );
    expect(out.native).toBe("1:65536;2:0;4:6291456;6:262144|*|*|m,a,s,p");
    expect(out.decideH2).toBe(out.native);
  });

  it("sees a different client as a different fingerprint", async () => {
    const out = await roundTrip(
      { enablePush: false, maxConcurrentStreams: 100, initialWindowSize: 10485760 },
      { ":method": "GET", ":scheme": "http", ":authority": "localhost", ":path": "/blog/post", "user-agent": "curl/8.7.1" }
    );
    expect(out.native).toBe("2:0;3:100;4:10485760|*|*|m,s,a,p");
  });
});
