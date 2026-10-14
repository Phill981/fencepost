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

  it("falls back to the leftmost x-forwarded-for entry", () => {
    const f = extract({
      method: "GET",
      path: "/a",
      headers: { "x-forwarded-for": " 198.51.100.1 , 10.0.0.1, 10.0.0.2" },
    });
    expect(f.ip).toBe("198.51.100.1");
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
    });
  });

  it("strips query strings from an explicit path", () => {
    const f = extract({ method: "GET", path: "/search?q=x" });
    expect(f.path).toBe("/search");
  });
});
