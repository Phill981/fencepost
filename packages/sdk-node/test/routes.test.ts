import { describe, expect, it } from "vitest";
import { matchesRoute } from "../src/routes.js";

describe("routes", () => {
  it("no configured routes matches everything", () => {
    expect(matchesRoute("/anything/at/all", undefined)).toBe(true);
    expect(matchesRoute("/x", [])).toBe(true);
  });

  it("matches exact literal paths", () => {
    expect(matchesRoute("/blog", ["/blog"])).toBe(true);
    expect(matchesRoute("/blog/", ["/blog"])).toBe(true); // trailing slash normalised
    expect(matchesRoute("/blog/post", ["/blog"])).toBe(false);
    expect(matchesRoute("/other", ["/blog"])).toBe(false);
  });

  it(":name matches exactly one segment", () => {
    expect(matchesRoute("/blog/hello", ["/blog/:slug"])).toBe(true);
    expect(matchesRoute("/blog", ["/blog/:slug"])).toBe(false);
    expect(matchesRoute("/blog/a/b", ["/blog/:slug"])).toBe(false);
  });

  it(":name* matches zero or more segments", () => {
    const routes = ["/blog/:path*"];
    expect(matchesRoute("/blog", routes)).toBe(true);
    expect(matchesRoute("/blog/a", routes)).toBe(true);
    expect(matchesRoute("/blog/a/b/c", routes)).toBe(true);
    expect(matchesRoute("/other/a", routes)).toBe(false);
  });

  it(":name+ matches one or more segments", () => {
    const routes = ["/docs/:rest+"];
    expect(matchesRoute("/docs", routes)).toBe(false);
    expect(matchesRoute("/docs/a", routes)).toBe(true);
    expect(matchesRoute("/docs/a/b", routes)).toBe(true);
  });

  it("'*' as the last segment matches one or more segments", () => {
    const routes = ["/blog/*"];
    expect(matchesRoute("/blog/a", routes)).toBe(true);
    expect(matchesRoute("/blog/a/b", routes)).toBe(true);
    expect(matchesRoute("/blog", routes)).toBe(false);
  });

  it("'*' mid-pattern matches exactly one segment", () => {
    const routes = ["/api/*/items"];
    expect(matchesRoute("/api/v1/items", routes)).toBe(true);
    expect(matchesRoute("/api/items", routes)).toBe(false);
    expect(matchesRoute("/api/v1/v2/items", routes)).toBe(false);
  });

  it("any of several patterns can match", () => {
    const routes = ["/blog/:path*", "/docs/*"];
    expect(matchesRoute("/docs/intro", routes)).toBe(true);
    expect(matchesRoute("/blog", routes)).toBe(true);
    expect(matchesRoute("/admin", routes)).toBe(false);
  });
});
