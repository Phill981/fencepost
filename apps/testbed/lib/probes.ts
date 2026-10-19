import type { ControlProbe, PolicyProbe } from "./lights";
import type { TestbedConfig } from "./config";

/** fetch with a deadline; never throws. */
export async function probeFetch(
  url: string,
  init: RequestInit & { timeoutMs?: number } = {}
): Promise<{ res: Response | null; error: string | null; ms: number }> {
  const { timeoutMs = 4000, ...rest } = init;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const started = Date.now();
  try {
    const res = await fetch(url, { ...rest, signal: controller.signal, cache: "no-store" });
    return { res, error: null, ms: Date.now() - started };
  } catch (err) {
    const cause = (err as { cause?: unknown }).cause;
    const inner = cause instanceof Error ? `: ${cause.message}` : "";
    const message = err instanceof Error ? (err.name === "AbortError" ? `timed out after ${timeoutMs} ms` : `${err.message}${inner}`) : String(err);
    return { res: null, error: message, ms: Date.now() - started };
  } finally {
    clearTimeout(timer);
  }
}

export async function probeControl(c: TestbedConfig): Promise<ControlProbe> {
  const { res, error, ms } = await probeFetch(`${c.controlUrl}/healthz`);
  if (!res) return { reachable: false, latencyMs: null, error, checkedAt: Date.now() };
  await res.arrayBuffer();
  return res.ok
    ? { reachable: true, latencyMs: ms, error: null, checkedAt: Date.now() }
    : { reachable: false, latencyMs: ms, error: `HTTP ${res.status}`, checkedAt: Date.now() };
}

/** The control plane's `/api/v1/...` with the management token and site. */
export function controlApi(c: TestbedConfig, path: string, params: Record<string, string> = {}): { url: string; headers: Record<string, string> } {
  const url = new URL(`${c.controlUrl}/api/v1${path}`);
  if (c.siteId) url.searchParams.set("site", c.siteId);
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
  const headers: Record<string, string> = { accept: "application/json" };
  if (c.mgmtToken) headers.authorization = `Bearer ${c.mgmtToken}`;
  return { url: url.toString(), headers };
}

interface PolicyDoc {
  version?: number;
  default_mode?: string;
  routes?: Array<{ pattern?: string; mode?: string }>;
  challenge?: { enabled?: boolean; routes?: string[] };
}

export async function probePolicy(c: TestbedConfig): Promise<PolicyProbe> {
  const { url, headers } = controlApi(c, "/policy");
  const { res, error } = await probeFetch(url, { headers });
  const at = Date.now();
  if (!res) return { version: null, defaultMode: null, routes: [], error, checkedAt: at };
  if (!res.ok) {
    await res.arrayBuffer();
    return { version: null, defaultMode: null, routes: [], error: `HTTP ${res.status}`, checkedAt: at };
  }
  try {
    const doc = (await res.json()) as PolicyDoc;
    return {
      version: typeof doc.version === "number" ? doc.version : null,
      defaultMode: typeof doc.default_mode === "string" ? doc.default_mode : null,
      routes: (doc.routes ?? [])
        .filter((r) => typeof r.pattern === "string")
        .map((r) => ({ pattern: r.pattern as string, mode: r.mode ?? "?" })),
      error: null,
      checkedAt: at,
    };
  } catch {
    return { version: null, defaultMode: null, routes: [], error: "not JSON", checkedAt: at };
  }
}

/** Probes are refreshed at most every `ttlMs`, so a 2 s poll never hammers the control plane. */
export function cached<T>(ttlMs: number, fn: () => Promise<T>): () => Promise<T | null> {
  let value: T | null = null;
  let at = 0;
  let inflight: Promise<T> | null = null;
  return async () => {
    if (Date.now() - at < ttlMs) return value;
    if (!inflight) {
      inflight = fn().then((v) => {
        value = v;
        at = Date.now();
        inflight = null;
        return v;
      });
    }
    // Serve the stale value while a refresh is in flight.
    if (value !== null) return value;
    return inflight;
  };
}
