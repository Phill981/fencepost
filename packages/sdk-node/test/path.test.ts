import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { challengePage, scriptJson } from "../src/challenge.js";
import { normalizePath, safeReturnTo } from "../src/path.js";
import { matchesRoute } from "../src/routes.js";

interface Case {
  name: string;
  in: string;
  want: string;
}

const vectors = JSON.parse(
  readFileSync(new URL("../../testdata/paths.json", import.meta.url), "utf8")
) as {
  normalize: Case[];
  returnTo: Case[];
  routes: Array<{ patterns: string[]; path: string; want: boolean }>;
  hostileReturnTo: string;
};

describe("path vectors (packages/testdata/paths.json)", () => {
  for (const c of vectors.normalize) {
    it(`normalize: ${c.name}`, () => {
      expect(normalizePath(c.in)).toBe(c.want);
      // Idempotent: normalising twice changes nothing.
      expect(normalizePath(normalizePath(c.in))).toBe(c.want);
    });
  }

  for (const c of vectors.returnTo) {
    it(`returnTo: ${c.name}`, () => {
      expect(safeReturnTo(c.in)).toBe(c.want);
    });
  }

  for (const c of vectors.routes) {
    it(`routes: ${c.patterns.join(",")} ${c.path}`, () => {
      expect(matchesRoute(normalizePath(c.path), c.patterns)).toBe(c.want);
    });
  }
});

describe("challenge page escaping", () => {
  it("a hostile returnTo cannot close the script element", () => {
    const html = challengePage({ token: "t.x", difficulty: 1, returnTo: vectors.hostileReturnTo });
    expect(html.split("</script>").length).toBe(2);
    expect(html.split("<script>").length).toBe(2);
    const cfg = /var c = (\{.*?\});\n/.exec(html)?.[1] ?? "";
    expect(cfg).not.toMatch(/[<>&\u2028\u2029]/);
    // The config still round-trips to the same string.
    expect(JSON.parse(cfg).returnTo).toBe(vectors.hostileReturnTo);
  });

  it("an off-site returnTo becomes /", () => {
    const html = challengePage({ token: "t.x", difficulty: 1, returnTo: "//evil.com/x" });
    expect(html).toContain('"returnTo":"/"');
  });

  it("scriptJson escapes exactly the dangerous characters", () => {
    expect(scriptJson({ a: "</script>&\u2028" })).toBe('{"a":"\\u003c/script\\u003e\\u0026\\u2028"}');
  });
});
