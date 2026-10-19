/**
 * The troubleshooting checklist. Each check is independent, never throws,
 * and returns pass/fail/warn/skip with the fix for a failure.
 */
import type { TestbedConfig } from "./config";
import { registry } from "./registry";
import { controlApi, probeFetch } from "./probes";
import { send } from "./runner";
import { humanSession, IPS, roundtripRequests } from "./visitors";

export type CheckStatus = "pass" | "fail" | "warn" | "skip";

export interface CheckResult {
  id: string;
  title: string;
  status: CheckStatus;
  /** What was observed. */
  detail: string;
  /** What to do; set on fail/warn/skip. */
  fix?: string;
  ms: number;
}

export interface CheckDef {
  id: string;
  title: string;
  /** What the check does, shown before it runs. */
  about: string;
  /** Rough duration, so the UI can say "takes up to 60 s". */
  slow?: boolean;
  run(c: TestbedConfig): Promise<Omit<CheckResult, "id" | "title" | "ms">>;
}

function decodeClaims(jwt: string): Record<string, unknown> | null {
  try {
    const payload = jwt.split(".")[1] ?? "";
    return JSON.parse(Buffer.from(payload, "base64url").toString("utf8")) as Record<string, unknown>;
  } catch {
    return null;
  }
}

const TOKEN_FIX =
  "Create a management token in the dashboard (Settings → Management tokens; it is shown once) and set FENCEPOST_MGMT_TOKEN. In the sim lab the control plane seeds one when FENCEPOST_SEED_MGMT_TOKEN is set (the compose file does).";

export const CHECKS: CheckDef[] = [
  {
    id: "config",
    title: "Configuration",
    about: "FENCEPOST_KEY, FENCEPOST_API, FENCEPOST_CONTROL_URL and the management token are set.",
    async run(c) {
      const missing = [!c.key && "FENCEPOST_KEY", !c.mgmtToken && "FENCEPOST_MGMT_TOKEN"].filter(Boolean) as string[];
      const detail = `decide ${c.apiUrl} · control ${c.controlUrl} · mode ${c.mode} · routes ${c.routes ? c.routes.join(", ") : "all"} · key ${c.key ? "set" : "missing"} · token ${c.mgmtToken ? "set" : "missing"}`;
      if (!c.key) return { status: "fail", detail, fix: "Set FENCEPOST_KEY to the site's secret key (dashboard → Install) and restart. Without it the SDK is a no-op." };
      if (missing.length) return { status: "warn", detail, fix: TOKEN_FIX };
      return { status: "pass", detail };
    },
  },
  {
    id: "license",
    title: "License (GET /v1/license)",
    about: "Asks the decision API for a license with the configured key, exactly as the SDK does at boot.",
    async run(c) {
      if (!c.key) return { status: "skip", detail: "no key", fix: "Set FENCEPOST_KEY first." };
      const { res, error, ms } = await probeFetch(`${c.apiUrl}/v1/license`, { headers: { authorization: `Bearer ${c.key}` } });
      if (!res) return { status: "fail", detail: `${c.apiUrl}/v1/license: ${error}`, fix: "The decision API is unreachable from this server. Check FENCEPOST_API (scheme, host, port), DNS and egress rules; in the lab the service name is http://decide:8080 from inside Docker and http://localhost:8100 from the host." };
      const body = await res.text();
      if (res.status === 402) return { status: "fail", detail: "HTTP 402 payment required", fix: "The subscription behind this key is inactive (trial over, payment failed or plan cancelled). Open Billing in the dashboard. The SDK is a fail-open no-op until the next refresh succeeds." };
      if (res.status === 401) return { status: "fail", detail: `HTTP 401: ${body.slice(0, 100)}`, fix: "The key is unknown to this decision API. Copy it again from the dashboard's Install page (keys are per site and a rotated key expires after 24 h) and make sure FENCEPOST_API points at the deployment the key belongs to." };
      if (!res.ok) return { status: "fail", detail: `HTTP ${res.status}: ${body.slice(0, 100)}`, fix: "The decision API answered with an error. A 503 means it could not reach its control plane for entitlements (CONTROL_URL / INTERNAL_TOKEN on the decide service)." };
      try {
        const json = JSON.parse(body) as { jwt?: string; tables?: unknown };
        const claims = json.jwt ? decodeClaims(json.jwt) : null;
        const exp = typeof claims?.exp === "number" ? new Date(claims.exp * 1000).toISOString() : "?";
        return {
          status: "pass",
          detail: `HTTP 200 in ${ms} ms · site ${String(claims?.site ?? "?")} · plan ${String(claims?.plan ?? "?")} · region ${String(claims?.region ?? "eu")} · tables ${typeof json.tables === "string" ? json.tables : "inline"} · expires ${exp}`,
        };
      } catch {
        return { status: "fail", detail: "HTTP 200 but the body is not the license JSON", fix: "FENCEPOST_API probably points at something that is not the decision API (a dashboard or a proxy returning HTML)." };
      }
    },
  },
  {
    id: "decide-health",
    title: "Decision API health and clock",
    about: "GET /healthz on the decision API; compares its Date header with this server's clock.",
    async run(c) {
      const { res, error, ms } = await probeFetch(`${c.apiUrl}/healthz`);
      if (!res) return { status: "fail", detail: `${c.apiUrl}/healthz: ${error}`, fix: "Same as the license check: the decision API is unreachable from here." };
      await res.arrayBuffer();
      if (!res.ok) return { status: "fail", detail: `HTTP ${res.status}`, fix: "The decision API is up but unhealthy; check its logs." };
      const date = res.headers.get("date");
      const skew = date ? Math.round((Date.parse(date) - Date.now()) / 1000) : null;
      const detail = `ok in ${ms} ms · clock skew ${skew === null ? "unknown (no Date header)" : `${skew} s`}`;
      if (skew !== null && Math.abs(skew) > 300) return { status: "fail", detail, fix: "The clocks differ by more than 5 minutes. License JWTs are time-bound: a skewed server rejects them. Run NTP (chrony/timesyncd) on this host." };
      if (skew !== null && Math.abs(skew) > 30) return { status: "warn", detail, fix: "More than 30 s of skew; sync the clock before it grows." };
      if (ms > 20) return { status: "warn", detail, fix: "A health round trip above 20 ms means decide calls will hit the SDK's 25 ms deadline and fail open. Use a decision API closer to this server." };
      return { status: "pass", detail };
    },
  },
  {
    id: "decide-call",
    title: "A decision through the SDK",
    about: "Sends one browser-like request to this site and checks that the middleware asked the decision API and got a verdict.",
    async run(c) {
      const reg = registry();
      if (!reg.sdk) return { status: "fail", detail: "middleware not loaded", fix: "No request has passed through middleware.ts yet; open any page of this site first." };
      const before = reg.sdk.status().decide;
      const r = await send(c.selfUrl, humanSession(IPS.roundtrip, "/pricing")[0]!);
      if (r.error) return { status: "fail", detail: `could not reach this server at ${c.selfUrl}: ${r.error}`, fix: "TESTBED_SELF_URL must be where this server listens from the inside (default http://127.0.0.1:PORT)." };
      const after = reg.sdk.status();
      const rec = reg.ring.toArray().find((d) => d.ip === IPS.roundtrip && d.path === "/pricing");
      if (!rec) return { status: "fail", detail: `HTTP ${r.status}, but no decision was recorded`, fix: "The path did not go through the middleware: check the matcher in middleware.ts and FENCEPOST_ROUTES." };
      const detail = `HTTP ${r.status} · source ${rec.source} · verdict ${rec.verdict} · mode ${rec.mode} · score ${rec.score ?? "-"} · ${rec.latencyMs} ms`;
      if (rec.source === "bypass") return { status: "warn", detail, fix: "/pricing is outside FENCEPOST_ROUTES, so the SDK did nothing. Fine if intended." };
      if (rec.source === "noop") return { status: "fail", detail, fix: "The SDK has no usable license (see the license check); every request passes through unfiltered." };
      if (rec.source === "error") return { status: "fail", detail: `${detail} · ${after.decide.lastError ?? "decide failed"}`, fix: after.decide.timeouts > before.timeouts ? "The decide call hit the 25 ms deadline. The decision API is too far from this server or overloaded." : "POST /v1/decide failed; see the decision API's logs and the license check." };
      if (after.decide.calls === before.calls && rec.source !== "cache" && rec.source !== "fastpath") return { status: "warn", detail, fix: "No decide call was counted; the verdict came from somewhere unexpected." };
      return { status: "pass", detail };
    },
  },
  {
    id: "control-health",
    title: "Control plane health",
    about: "GET /healthz on FENCEPOST_CONTROL_URL.",
    async run(c) {
      const { res, error, ms } = await probeFetch(`${c.controlUrl}/healthz`);
      if (!res) return { status: "fail", detail: `${c.controlUrl}/healthz: ${error}`, fix: "The control plane is unreachable from here. The SDK does not need it, but the dashboard, policy and round-trip checks do. Check FENCEPOST_CONTROL_URL (http://control:8000 inside the lab's Docker network, http://localhost:8000 from the host)." };
      await res.arrayBuffer();
      return res.ok ? { status: "pass", detail: `ok in ${ms} ms` } : { status: "fail", detail: `HTTP ${res.status}`, fix: "The control plane is up but unhealthy (database?). Check its logs." };
    },
  },
  {
    id: "cors",
    title: "CORS for the dashboard origin",
    about: "Asks the control plane with Origin: <dashboard> and expects Access-Control-Allow-Origin back.",
    async run(c) {
      const { res, error } = await probeFetch(`${c.controlUrl}/healthz`, { headers: { origin: c.dashboardOrigin } });
      if (!res) return { status: "skip", detail: `control unreachable: ${error}`, fix: "Fix the control plane health check first." };
      await res.arrayBuffer();
      const allow = res.headers.get("access-control-allow-origin");
      const creds = res.headers.get("access-control-allow-credentials");
      if (allow === c.dashboardOrigin || allow === "*") {
        return { status: "pass", detail: `Access-Control-Allow-Origin: ${allow}${creds ? ` · credentials ${creds}` : ""}` };
      }
      return { status: "fail", detail: `no Access-Control-Allow-Origin for ${c.dashboardOrigin} (got ${allow ?? "nothing"})`, fix: `Add ${c.dashboardOrigin} to FENCEPOST_CORS_ORIGINS on the control plane (comma-separated, scheme + host + port, no path). Without it the dashboard's browser calls fail and it silently falls back to mock data.` };
    },
  },
  {
    id: "policy",
    title: "Policy from the control plane",
    about: "GET /api/v1/policy with the management token: version, default mode and route modes.",
    async run(c) {
      if (!c.mgmtToken) return { status: "skip", detail: "no management token", fix: TOKEN_FIX };
      const { url, headers } = controlApi(c, "/policy");
      const { res, error, ms } = await probeFetch(url, { headers });
      if (!res) return { status: "fail", detail: error ?? "unreachable", fix: "See the control plane health check." };
      const body = await res.text();
      if (res.status === 401) return { status: "fail", detail: `HTTP 401: ${body.slice(0, 80)}`, fix: "The management token is wrong or expired. Create a new one in Settings → Management tokens." };
      if (res.status === 429) return { status: "warn", detail: "HTTP 429 rate limited", fix: "The management API allows 600 requests per minute per token; the console's polling and the checks share it. Wait a minute." };
      if (!res.ok) return { status: "fail", detail: `HTTP ${res.status}: ${body.slice(0, 80)}`, fix: "A 404 or 'no site' means FENCEPOST_SITE_ID is not a site of the token's organisation; leave it empty to use the first site." };
      try {
        const doc = JSON.parse(body) as { version?: number; default_mode?: string; routes?: Array<{ pattern: string; mode: string; actions?: Record<string, string> }>; challenge?: { enabled?: boolean } };
        const routes = (doc.routes ?? []).map((r) => `${r.pattern} ${r.mode}${r.actions ? ` {${Object.entries(r.actions).map(([k, v]) => `${k}:${v}`).join(", ")}}` : ""}`).join(" · ");
        return { status: "pass", detail: `version ${doc.version ?? "?"} · default ${doc.default_mode ?? "?"} · ${routes || "no route rules"} · challenge ${doc.challenge?.enabled ? "on" : "off"} · ${ms} ms` };
      } catch {
        return { status: "fail", detail: "not JSON", fix: "FENCEPOST_CONTROL_URL does not point at the control plane's API." };
      }
    },
  },
  {
    id: "events-roundtrip",
    title: "Event round trip (SDK → decision API → dashboard)",
    about: "Sends 20 marked requests to a unique /blog path, waits for the SDK's 5 s flush, then polls the control plane's traffic API until the route shows up (up to 75 s).",
    slow: true,
    async run(c) {
      if (!c.mgmtToken) return { status: "skip", detail: "no management token", fix: TOKEN_FIX };
      const reg = registry();
      if (!reg.sdk) return { status: "fail", detail: "middleware not loaded", fix: "Open any page of this site first." };
      const nonce = Math.random().toString(36).slice(2, 10);
      const route = `/blog/roundtrip-${nonce}`;
      const before = reg.sdk.status().events;
      const started = Date.now();
      let errors = 0;
      for (const r of roundtripRequests(nonce)) if ((await send(c.selfUrl, r)).error) errors += 1;
      if (errors) return { status: "fail", detail: `${errors} of 20 requests to ${c.selfUrl} failed`, fix: "TESTBED_SELF_URL must be reachable from inside this server." };
      const rec = reg.ring.toArray().find((d) => d.path === route);
      if (!rec) return { status: "fail", detail: "no decision recorded for the marked path", fix: "The path did not reach the middleware (matcher or FENCEPOST_ROUTES)." };
      if (rec.source === "bypass") return { status: "fail", detail: `${route} is outside FENCEPOST_ROUTES (source bypass)`, fix: "Include /blog/:path* in FENCEPOST_ROUTES, or leave it unset, so the marked requests are decided and reported." };
      if (rec.source === "noop") return { status: "fail", detail: "the SDK has no license (source noop): nothing is reported", fix: "Fix the license check first." };
      const { url, headers } = controlApi(c, "/traffic", { range: "1h", route, limit: "5" });
      const deadline = started + 75_000;
      let last = "";
      while (Date.now() < deadline) {
        await new Promise((r) => setTimeout(r, 3000));
        const { res, error } = await probeFetch(url, { headers, timeoutMs: 8000 });
        if (!res) {
          last = error ?? "unreachable";
          continue;
        }
        const text = await res.text();
        if (!res.ok) {
          last = `HTTP ${res.status}`;
          if (res.status === 401) break;
          continue;
        }
        try {
          const page = JSON.parse(text) as { rows?: Array<{ route?: string; family?: string; action?: string; monitor?: boolean }>; demo?: boolean };
          if (page.demo) return { status: "fail", detail: "the control plane answered with demo data", fix: "The control plane has no ClickHouse (FENCEPOST_CLICKHOUSE_URL unset) or the dashboard is in demo mode; events are not being stored." };
          const hit = (page.rows ?? []).find((r) => r.route === route);
          if (hit) {
            const ev = reg.sdk.status().events;
            return {
              status: "pass",
              detail: `arrived after ${Math.round((Date.now() - started) / 1000)} s · family ${hit.family ?? "?"} · action ${hit.action ?? "?"}${hit.monitor ? " (monitor)" : ""} · SDK sent ${ev.sent - before.sent} rows in ${ev.batches - before.batches} batch(es)`,
            };
          }
          last = "not there yet";
        } catch {
          last = "not JSON";
        }
      }
      const ev = reg.sdk.status().events;
      const sdkSide = ev.batches - before.batches === 0 ? "the SDK did not flush a batch (events.batches unchanged)" : ev.failed - before.failed > 0 ? `the decision API refused the batch (${ev.lastError})` : `the SDK sent ${ev.sent - before.sent} rows and the API accepted them`;
      return {
        status: "fail",
        detail: `${route} did not appear in /api/v1/traffic within 75 s (last: ${last}) · ${sdkSide}`,
        fix: ev.batches - before.batches === 0
          ? "The SDK flushes every 5 s or at 50 rows; a batch should have left. If the License light is not green, events are dropped."
          : ev.failed - before.failed > 0
            ? "POST /v1/events was refused: check the decision API's logs and its event sink configuration (EVENTS_SINK, KAFKA_BROKERS, CLICKHOUSE_URL)."
            : "The API accepted the rows but the control plane cannot see them. Follow the pipeline: decide → (Kafka → scorer →) ClickHouse of the site's data region → control's FENCEPOST_CLICKHOUSE_URL(_US). Check the scorer's logs and that the site's region matches the configured store.",
      };
    },
  },
];

export function findCheck(id: string): CheckDef | undefined {
  return CHECKS.find((c) => c.id === id);
}

export async function runCheck(def: CheckDef, c: TestbedConfig): Promise<CheckResult> {
  const started = Date.now();
  try {
    const r = await def.run(c);
    return { id: def.id, title: def.title, ms: Date.now() - started, ...r };
  } catch (err) {
    return { id: def.id, title: def.title, status: "fail", detail: `check crashed: ${err instanceof Error ? err.message : String(err)}`, ms: Date.now() - started };
  }
}
