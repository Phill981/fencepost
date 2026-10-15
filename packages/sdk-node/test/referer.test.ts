import { describe, expect, it } from "vitest";
import { extract, refererHost } from "../src/extract.js";

describe("refererHost (data-minimised referer)", () => {
  it("reduces a full URL to its lowercased host", () => {
    expect(refererHost("https://ChatGPT.com/c/abc-123?q=secret#frag")).toBe("chatgpt.com");
  });

  it("strips a leading www., the port and userinfo", () => {
    expect(refererHost("https://www.Perplexity.ai:8443/search/x")).toBe("perplexity.ai");
    expect(refererHost("http://user:pw@news.ycombinator.com/item?id=1")).toBe(
      "news.ycombinator.com"
    );
  });

  it("never keeps the path or query", () => {
    const host = refererHost("https://claude.ai/chat/1234?token=abc&email=a@b.c");
    expect(host).toBe("claude.ai");
    expect(host).not.toContain("/");
    expect(host).not.toContain("?");
    expect(host).not.toContain("token");
  });

  it("is empty for same-site referers (with or without www/port)", () => {
    expect(refererHost("https://example.com/blog", "example.com")).toBe("");
    expect(refererHost("https://www.example.com/blog", "example.com:443")).toBe("");
    expect(refererHost("https://example.com/", "WWW.Example.com")).toBe("");
    expect(refererHost("https://example.com/", "example.com, proxy.internal")).toBe("");
  });

  it("is empty for absent, malformed or non-http referers", () => {
    expect(refererHost(null)).toBe("");
    expect(refererHost(undefined)).toBe("");
    expect(refererHost("")).toBe("");
    expect(refererHost("not a url")).toBe("");
    expect(refererHost("/relative/path")).toBe("");
    expect(refererHost("android-app://com.google.android.gm/")).toBe("");
    expect(refererHost("javascript:alert(1)")).toBe("");
    expect(refererHost("https://" + "a".repeat(5000) + ".com/")).toBe("");
  });

  it("keeps cross-site hosts when the request host differs", () => {
    expect(refererHost("https://gemini.google.com/app/1", "example.com")).toBe(
      "gemini.google.com"
    );
  });
});

describe("extract → refererHost", () => {
  it("compares against the request host header", () => {
    const same = extract({
      path: "/a",
      headers: { host: "shop.test", referer: "https://shop.test/cart?id=9" },
    });
    expect(same.refererHost).toBe("");
    const cross = extract({
      path: "/a",
      headers: { host: "shop.test", referer: "https://www.chatgpt.com/c/42?x=1" },
    });
    expect(cross.refererHost).toBe("chatgpt.com");
  });

  it("is empty without a referer", () => {
    expect(extract({ path: "/a", headers: { host: "shop.test" } }).refererHost).toBe("");
  });
});
