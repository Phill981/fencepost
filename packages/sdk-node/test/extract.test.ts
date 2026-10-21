import { describe, expect, it } from "vitest";
import { extract } from "../src/extract.js";

describe("extract", () => {
  it("prefers the socket-provided ip over x-forwarded-for", () => {
    const f = extract({
      ip: "203.0.113.9",
      method: "GET",
      path: "/a",
      headers: { "x-forwarded-for": "198.51.100.1, 10.0.0.1" },
    });
    expect(f.ip).toBe("203.0.113.9");
  });

  it("without trustedProxies never reads x-forwarded-for (socket peer only)", () => {
    const headers = { "x-forwarded-for": " 198.51.100.1 , 10.0.0.1, 10.0.0.2" };
    expect(extract({ method: "GET", path: "/a", headers }).ip).toBeNull();
    expect(extract({ ip: "::ffff:203.0.113.4", method: "GET", path: "/a", headers }).ip).toBe(
      "203.0.113.4"
    );
  });

  it("extracts selected headers in canonical order as [name, value] pairs", () => {
    const f = extract({
      method: "get",
      path: "/a",
      headers: {
        "sec-fetch-mode": "navigate",
        accept: "text/html",
        referer: "https://example.com/",
        "accept-language": "en-US",
        "x-unrelated": "nope",
      },
    });
    expect(f.hdr).toEqual([
      ["accept", "text/html"],
      ["accept-language", "en-US"],
      ["referer", "https://example.com/"],
      ["sec-fetch-mode", "navigate"],
    ]);
    expect(f.method).toBe("GET");
  });

  it("reads the fencepost token from the header, then the cookie", () => {
    const viaHeader = extract({
      method: "GET",
      path: "/",
      headers: { "x-fencepost-token": "tok_abc" },
    });
    expect(viaHeader.tok).toBe("tok_abc");

    const viaCookie = extract({
      method: "GET",
      path: "/",
      headers: { cookie: "theme=dark; _fencepost=tok_cookie; other=1" },
    });
    expect(viaCookie.tok).toBe("tok_cookie");

    const none = extract({ method: "GET", path: "/", headers: {} });
    expect(none.tok).toBeNull();
  });

  it("supports Headers-like objects and derives the path from url", () => {
    const headers = new Headers({ "user-agent": "TestUA/1.0" });
    const f = extract({
      method: "POST",
      url: "https://example.com/blog/post?x=1",
      headers,
    });
    expect(f.ua).toBe("TestUA/1.0");
    expect(f.path).toBe("/blog/post");
  });

  it("handles missing headers, method, and path without throwing", () => {
    const f = extract({});
    expect(f).toEqual({
      ip: null,
      ua: null,
      hdr: [],
      path: "/",
      method: "GET",
      tok: null,
      authority: null,
      query: null,
      refererHost: "",
    });
  });

  it("strips query strings from an explicit path", () => {
    const f = extract({ method: "GET", path: "/search?q=x" });
    expect(f.path).toBe("/search");
  });

  describe("Web Bot Auth forwarding", () => {
    const signedHeaders = {
      host: "example.com",
      "user-agent": "Mozilla/5.0 ChatGPT-User/1.0",
      "signature-agent": '"https://chatgpt.com"',
      "signature-input": 'sig1=("@authority" "signature-agent");created=1;keyid="k";tag="web-bot-auth"',
      signature: "sig1=:AAAA:",
    };

    it("forwards the signature headers verbatim, in order", () => {
      const f = extract({ path: "/docs", headers: signedHeaders });
      const names = f.hdr.map(([n]) => n);
      expect(names).toEqual(["signature", "signature-input", "signature-agent"]);
      expect(f.hdr.find(([n]) => n === "signature")?.[1]).toBe("sig1=:AAAA:");
    });

    it("sends the host and query only for signed requests", () => {
      const signed = extract({ path: "/search?q=x", headers: signedHeaders });
      expect(signed.authority).toBe("example.com");
      expect(signed.query).toBe("q=x");
      // The routing path itself never carries the query.
      expect(signed.path).toBe("/search");

      const plain = extract({ path: "/search?q=x", headers: { host: "example.com" } });
      // Ordinary traffic keeps the data-minimised shape: no host, no query.
      expect(plain.authority).toBeNull();
      expect(plain.query).toBeNull();
    });

    it("falls back to x-forwarded-host behind a proxy", () => {
      const rest: Record<string, string> = { ...signedHeaders };
      delete rest.host;
      const f = extract({ path: "/", headers: { ...rest, "x-forwarded-host": "public.example" } });
      expect(f.authority).toBe("public.example");
    });

    it("reads the query from a url when there is no path", () => {
      const f = extract({ url: "https://example.com/a?b=1#frag", headers: signedHeaders });
      expect(f.query).toBe("b=1");
    });
  });
});
