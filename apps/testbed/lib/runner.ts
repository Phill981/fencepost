import type { SimRequest, VisitorProfile } from "./visitors";

export interface SimResult {
  path: string;
  status: number;
  /** X-Fencepost-Request-Id on enforced responses (the pass-through adds no headers in Next.js). */
  requestId: string | null;
  ms: number;
  /** A challenge page, a 402 body or a 403 body: the first line only. */
  note: string | null;
  error: string | null;
}

export interface RunSummary {
  profile: string;
  label: string;
  ip: string;
  startedAt: number;
  ms: number;
  results: SimResult[];
  statuses: Record<string, number>;
}

/** Send one request to this server and describe what came back. */
export async function send(selfUrl: string, r: SimRequest, timeoutMs = 10_000): Promise<SimResult> {
  const started = Date.now();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${selfUrl}${r.path}`, {
      method: r.method ?? "GET",
      headers: r.headers,
      redirect: "manual",
      signal: controller.signal,
      cache: "no-store",
    });
    let note: string | null = null;
    const type = res.headers.get("content-type") ?? "";
    if (res.status >= 400 || res.headers.has("crawler-charged") || res.headers.has("crawler-price")) {
      const text = (await res.text()).split("\n")[0] ?? "";
      note = text.slice(0, 120);
      for (const h of ["crawler-price", "crawler-charged", "crawler-error", "retry-after"]) {
        const v = res.headers.get(h);
        if (v) note = `${note ? `${note} · ` : ""}${h}: ${v}`;
      }
    } else if (res.status === 200 && type.includes("text/html")) {
      const text = await res.text();
      if (text.includes("Checking your browser")) note = "challenge page (proof of work)";
    } else {
      await res.arrayBuffer();
    }
    return {
      path: r.path,
      status: res.status,
      requestId: res.headers.get("x-fencepost-request-id"),
      ms: Date.now() - started,
      note,
      error: null,
    };
  } catch (err) {
    return {
      path: r.path,
      status: 0,
      requestId: null,
      ms: Date.now() - started,
      note: null,
      error: err instanceof Error ? err.message : String(err),
    };
  } finally {
    clearTimeout(timer);
  }
}

/** Run a profile's requests in order (a visitor is sequential), never throws. */
export async function runProfile(selfUrl: string, profile: VisitorProfile): Promise<RunSummary> {
  const startedAt = Date.now();
  const results: SimResult[] = [];
  for (const r of profile.requests) results.push(await send(selfUrl, r));
  const statuses: Record<string, number> = {};
  for (const r of results) {
    const key = r.error ? "error" : String(r.status);
    statuses[key] = (statuses[key] ?? 0) + 1;
  }
  return { profile: profile.id, label: profile.label, ip: profile.ip, startedAt, ms: Date.now() - startedAt, results, statuses };
}
