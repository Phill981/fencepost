import type { Mode, OnError } from "@fencepost/node";

/**
 * Everything the testbed reads from the environment, resolved once. Secrets
 * are never sent to the browser: `publicConfig()` is what the console sees.
 */
export interface TestbedConfig {
  key: string | undefined;
  /** Decision API base URL (FENCEPOST_API, or the SDK's own FENCEPOST_API_URL). */
  apiUrl: string;
  controlUrl: string;
  /** Management token for the control plane's /api/v1 (policy + event round trip). */
  mgmtToken: string | undefined;
  /** Site id for `?site=` on the control API; empty = the token's first site. */
  siteId: string | undefined;
  mode: Mode;
  routes: string[] | undefined;
  onError: OnError;
  /**
   * The SDK's `trustedProxies`. Default: trust every hop, so the leftmost
   * X-Forwarded-For entry each simulated visitor sets is taken as its address
   * (the deliberate spoof the visitor profiles need). Never copy this into a
   * real site. FENCEPOST_TRUSTED_PROXIES (comma-separated) overrides it.
   */
  trustedProxies: string[];
  /** Origin the CORS check asks for (the dashboard's). */
  dashboardOrigin: string;
  /** Where the simulated visitors are sent (this server, from the inside). */
  selfUrl: string;
  port: number;
}

function env(name: string): string | undefined {
  const v = process.env[name];
  return v !== undefined && v.trim().length > 0 ? v.trim() : undefined;
}

function trimSlash(url: string): string {
  return url.replace(/\/+$/, "");
}

export function parseRoutes(raw: string | undefined): string[] | undefined {
  if (!raw) return undefined;
  const list = raw
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s.length > 0);
  return list.length > 0 ? list : undefined;
}

/** Trust every address: the testbed's spoofed X-Forwarded-For wins. */
export const SPOOF_TRUSTED_PROXIES: readonly string[] = ["0.0.0.0/0", "::/0"];

export function parseMode(raw: string | undefined): Mode {
  const v = (raw ?? "").trim().toLowerCase();
  return v === "enforce" || v === "off" ? v : "monitor";
}

export function loadConfig(e: Record<string, string | undefined> = process.env): TestbedConfig {
  const get = (name: string) => {
    const v = e[name];
    return v !== undefined && v.trim().length > 0 ? v.trim() : undefined;
  };
  const port = Number(get("PORT") ?? "8090") || 8090;
  const dashboardOrigin = trimSlash(get("FENCEPOST_DASHBOARD_ORIGIN") ?? "http://localhost:8080");
  return {
    key: get("FENCEPOST_KEY"),
    apiUrl: trimSlash(get("FENCEPOST_API") ?? get("FENCEPOST_API_URL") ?? "http://localhost:8100"),
    controlUrl: trimSlash(get("FENCEPOST_CONTROL_URL") ?? "http://localhost:8000"),
    mgmtToken: get("FENCEPOST_MGMT_TOKEN"),
    siteId: get("FENCEPOST_SITE_ID"),
    mode: parseMode(get("FENCEPOST_MODE")),
    routes: parseRoutes(get("FENCEPOST_ROUTES")),
    onError: get("FENCEPOST_ON_ERROR") === "allow-flagged" ? "allow-flagged" : "allow",
    trustedProxies: parseRoutes(get("FENCEPOST_TRUSTED_PROXIES")) ?? [...SPOOF_TRUSTED_PROXIES],
    dashboardOrigin,
    selfUrl: trimSlash(get("TESTBED_SELF_URL") ?? `http://127.0.0.1:${port}`),
    port,
  };
}

let cached: TestbedConfig | null = null;

export function config(): TestbedConfig {
  if (!cached) cached = loadConfig();
  return cached;
}

/** Mask a secret for display: prefix + length, never the value. */
export function maskSecret(secret: string | undefined): string | null {
  if (!secret) return null;
  const prefix = secret.slice(0, Math.min(8, Math.max(0, secret.length - 4)));
  return `${prefix}… (${secret.length} chars)`;
}

/** The part of the config the browser may see. */
export function publicConfig(c: TestbedConfig = config()) {
  return {
    key: maskSecret(c.key),
    apiUrl: c.apiUrl,
    controlUrl: c.controlUrl,
    mgmtToken: c.mgmtToken ? "set" : null,
    siteId: c.siteId ?? null,
    mode: c.mode,
    routes: c.routes ?? null,
    onError: c.onError,
    trustedProxies: c.trustedProxies,
    dashboardOrigin: c.dashboardOrigin,
    selfUrl: c.selfUrl,
  };
}

/** Unused env names surface as a hint when FENCEPOST_KEY is missing. */
export { env };
