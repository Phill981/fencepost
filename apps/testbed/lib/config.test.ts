import { describe, expect, it } from "vitest";
import { loadConfig, maskSecret, parseMode, parseRoutes, publicConfig } from "./config";

describe("config", () => {
  it("has lab-friendly defaults", () => {
    const c = loadConfig({});
    expect(c.apiUrl).toBe("http://localhost:8100");
    expect(c.controlUrl).toBe("http://localhost:8000");
    expect(c.mode).toBe("monitor");
    expect(c.routes).toBeUndefined();
    expect(c.onError).toBe("allow");
    expect(c.selfUrl).toBe("http://127.0.0.1:8090");
    expect(c.dashboardOrigin).toBe("http://localhost:8080");
    expect(c.trustedProxies).toEqual(["0.0.0.0/0", "::/0"]);
  });

  it("reads FENCEPOST_TRUSTED_PROXIES instead of the spoofable default", () => {
    expect(loadConfig({ FENCEPOST_TRUSTED_PROXIES: "loopback, private" }).trustedProxies).toEqual([
      "loopback",
      "private",
    ]);
  });

  it("reads every variable and strips trailing slashes", () => {
    const c = loadConfig({
      FENCEPOST_KEY: " fp_test_dev ",
      FENCEPOST_API: "http://decide:8080/",
      FENCEPOST_CONTROL_URL: "http://control:8000/",
      FENCEPOST_MGMT_TOKEN: "fpm_x",
      FENCEPOST_SITE_ID: "site_1",
      FENCEPOST_MODE: "Enforce",
      FENCEPOST_ROUTES: "/blog/:path*, /docs/*",
      FENCEPOST_ON_ERROR: "allow-flagged",
      FENCEPOST_DASHBOARD_ORIGIN: "http://localhost:8080/",
      PORT: "3005",
    });
    expect(c.key).toBe("fp_test_dev");
    expect(c.apiUrl).toBe("http://decide:8080");
    expect(c.controlUrl).toBe("http://control:8000");
    expect(c.mgmtToken).toBe("fpm_x");
    expect(c.siteId).toBe("site_1");
    expect(c.mode).toBe("enforce");
    expect(c.routes).toEqual(["/blog/:path*", "/docs/*"]);
    expect(c.onError).toBe("allow-flagged");
    expect(c.selfUrl).toBe("http://127.0.0.1:3005");
  });

  it("falls back to the SDK's FENCEPOST_API_URL", () => {
    expect(loadConfig({ FENCEPOST_API_URL: "https://api.fencepost.dev" }).apiUrl).toBe(
      "https://api.fencepost.dev"
    );
  });

  it("parses modes and routes defensively", () => {
    expect(parseMode(undefined)).toBe("monitor");
    expect(parseMode("off")).toBe("off");
    expect(parseMode("nonsense")).toBe("monitor");
    expect(parseRoutes("")).toBeUndefined();
    expect(parseRoutes(" , ")).toBeUndefined();
  });

  it("never exposes secrets to the browser", () => {
    const c = loadConfig({ FENCEPOST_KEY: "fp_test_dev_secret_value", FENCEPOST_MGMT_TOKEN: "fpm_abc" });
    const pub = publicConfig(c);
    expect(JSON.stringify(pub)).not.toContain("secret_value");
    expect(JSON.stringify(pub)).not.toContain("fpm_abc");
    expect(pub.key).toBe("fp_test_… (24 chars)");
    expect(pub.mgmtToken).toBe("set");
    expect(maskSecret(undefined)).toBeNull();
    expect(maskSecret("abc")).toBe("… (3 chars)");
  });
});
