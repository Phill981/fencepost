import { describe, expect, it } from "vitest";

import {
  CHALLENGE_COOKIE,
  CHALLENGE_MARKER,
  canChallenge,
  challengeHeaders,
  challengePage,
  isAssetPath,
  tokenFromRequest,
} from "../src/challenge.js";
import { createFencepost } from "../src/core.js";

const html = { accept: "text/html,application/xhtml+xml" };

describe("isAssetPath", () => {
  it("recognises page subresources", () => {
    for (const p of ["/app.js", "/a/b/style.css", "/img/logo.png", "/f.woff2"]) {
      expect(isAssetPath(p)).toBe(true);
    }
  });

  it("treats documents and extensionless paths as pages", () => {
    for (const p of ["/", "/blog/post", "/docs/", "/api/v1/things", "/a.b/c"]) {
      expect(isAssetPath(p)).toBe(false);
    }
  });

  it("ignores query strings and fragments", () => {
    expect(isAssetPath("/app.js?v=2")).toBe(true);
    expect(isAssetPath("/blog/post?x=.js")).toBe(false);
  });
});

describe("canChallenge", () => {
  it("only challenges HTML navigations", () => {
    expect(canChallenge("/blog/post", html)).toBe(true);
    // An API client or a fetch() call never gets a page back.
    expect(canChallenge("/api/things", { accept: "application/json" })).toBe(false);
    expect(canChallenge("/blog/post", {})).toBe(false);
  });

  it("never challenges an asset even when it accepts html", () => {
    expect(canChallenge("/app.js", html)).toBe(false);
  });

  it("refuses to challenge twice for one navigation", () => {
    expect(canChallenge(`/blog/post?${CHALLENGE_MARKER}=1`, html)).toBe(false);
  });
});

describe("tokenFromRequest", () => {
  it("reads the header form", () => {
    expect(tokenFromRequest({ "x-fencepost-token": "abc" })).toBe("abc");
  });

  it("reads the cookie form among others", () => {
    const cookie = `other=1; ${CHALLENGE_COOKIE}=tok.en.42; last=2`;
    expect(tokenFromRequest({ cookie })).toBe("tok.en.42");
  });

  it("returns null when there is nothing to read", () => {
    expect(tokenFromRequest({})).toBeNull();
    expect(tokenFromRequest({ cookie: "a=1; b=2" })).toBeNull();
  });
});

describe("challengePage", () => {
  const token = "cGF5bG9hZA.c2ln";
  const page = challengePage({ token, difficulty: 16, returnTo: "/blog/post" });

  it("is self-contained: no external assets", () => {
    expect(page).not.toMatch(/<script[^>]+src=/);
    expect(page).not.toMatch(/<link[^>]+stylesheet/);
  });

  it("carries the token, difficulty and return path", () => {
    expect(page).toContain(token);
    expect(page).toContain('"difficulty":16');
    expect(page).toContain("/blog/post");
  });

  it("sets the same cookie the SDK reads back as tok", () => {
    expect(page).toContain(`"cookie":"${CHALLENGE_COOKIE}"`);
  });

  it("guards against a reload loop with the marker", () => {
    expect(page).toContain(`"marker":"${CHALLENGE_MARKER}"`);
  });

  it("degrades to the page when JavaScript is off", () => {
    expect(page).toContain("<noscript>");
  });

  it("is small enough to be inlined without thought", () => {
    expect(page.length).toBeLessThan(4096);
  });

  it("is served uncached as HTML", () => {
    expect(challengeHeaders()["content-type"]).toContain("text/html");
    expect(challengeHeaders()["cache-control"]).toBe("no-store");
  });
});

// --------------------------------------------------------------------------
// End-to-end through the SDK
// --------------------------------------------------------------------------

/** A fetch stub that answers the license call and one decide response. */
function stubFetch(decide: Record<string, unknown>) {
  return async (url: string): Promise<Response> => {
    if (url.endsWith("/v1/license")) {
      return new Response(
        JSON.stringify({
          jwt: "header.payload.sig",
          tables: { version: "v1", families: [], search_engines: [] },
          policy: {},
          exp: Math.floor(Date.now() / 1000) + 3600,
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    }
    if (url.endsWith("/v1/decide")) {
      return new Response(JSON.stringify(decide), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    }
    return new Response("{}", { status: 200 });
  };
}

const challenged = {
  verdict: "allow",
  score: 40,
  mode: "enforce",
  challenge_required: true,
  challenge: "cGF5bG9hZA.c2ln",
  challenge_difficulty: 12,
};

async function decide(
  response: Record<string, unknown>,
  request: { path: string; headers: Record<string, string> },
) {
  const fp = createFencepost({
    key: "fp_test_dev",
    mode: "enforce",
    apiUrl: "https://decide.test",
    fetchImpl: stubFetch(response) as unknown as typeof fetch,
  });
  try {
    return await fp.handle({
      ip: "203.0.113.9",
      method: "GET",
      path: request.path,
      headers: request.headers,
    });
  } finally {
    fp.close();
  }
}

describe("challenge through handle()", () => {
  it("serves the page for an HTML navigation", async () => {
    const d = await decide(challenged, { path: "/blog/post", headers: html });
    expect(d.plan.kind).toBe("respond");
    expect(d.plan.status).toBe(200);
    expect(d.plan.body).toContain("Checking your browser");
    expect(d.reason).toBe("challenge");
  });

  it("a protocol-relative target cannot redirect off-site", async () => {
    for (const path of ["//evil.com", "/%2F%2Fevil.com/", "/\\evil.com", "/%5C%5Cevil.com"]) {
      const d = await decide(challenged, { path, headers: html });
      expect(d.plan.kind).toBe("respond");
      const cfg = JSON.parse(/var c = (\{.*?\});\n/.exec(d.plan.body ?? "")?.[1] ?? "{}");
      expect(cfg.returnTo.startsWith("//")).toBe(false);
      expect(cfg.returnTo.startsWith("/\\")).toBe(false);
    }
  });

  it("an encoded script tag in the path stays inside the string", async () => {
    const d = await decide(challenged, {
      path: "/%3C/script%3E%3Cscript%3Ealert(1)%3C/script%3E",
      headers: html,
    });
    expect((d.plan.body ?? "").split("</script>").length).toBe(2);
  });

  it("passes an API call through untouched", async () => {
    const d = await decide(challenged, {
      path: "/api/things",
      headers: { accept: "application/json" },
    });
    expect(d.plan.kind).toBe("pass");
    expect(d.plan.body).toBeUndefined();
  });

  it("passes an asset through untouched", async () => {
    const d = await decide(challenged, { path: "/app.js", headers: html });
    expect(d.plan.kind).toBe("pass");
  });

  it("never interrupts in monitor mode", async () => {
    const d = await decide(
      { ...challenged, mode: "monitor" },
      { path: "/blog/post", headers: html },
    );
    expect(d.plan.kind).toBe("pass");
  });

  it("fails open when the challenge payload is unusable", async () => {
    const d = await decide(
      { ...challenged, challenge: "" },
      { path: "/blog/post", headers: html },
    );
    // No token to build a page from: the request continues rather than failing.
    expect(d.plan.kind).toBe("pass");
  });
});

describe("challenge reload guard and return address", () => {
  it("never challenges the reload that carries the marker", async () => {
    // The guard used to look for the marker in the query-stripped path, so it
    // never fired and a browser that could not pass would reload forever.
    const d = await decide(challenged, {
      path: `/blog/post?${CHALLENGE_MARKER}=1`,
      headers: html,
    });
    expect(d.plan.kind).toBe("pass");
  });

  it("keeps the visitor's query in the return address", async () => {
    const d = await decide(challenged, { path: "/search?q=shoes", headers: html });
    expect(d.plan.kind).toBe("respond");
    expect(d.plan.body).toContain('"returnTo":"/search?q=shoes"');
  });
});
