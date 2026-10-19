import type { FencepostStatus } from "@fencepost/node";

export type Level = "ok" | "warn" | "bad" | "off";

export interface Light {
  id: string;
  label: string;
  value: string;
  level: Level;
  /** What to do when the light is not green. */
  hint?: string;
}

export interface ControlProbe {
  reachable: boolean;
  latencyMs: number | null;
  error: string | null;
  checkedAt: number | null;
}

export interface PolicyProbe {
  version: number | null;
  defaultMode: string | null;
  routes: Array<{ pattern: string; mode: string }>;
  error: string | null;
  checkedAt: number | null;
}

export interface LightsInput {
  status: FencepostStatus | null;
  control: ControlProbe | null;
  policy: PolicyProbe | null;
  controlUrl: string;
  hasMgmtToken: boolean;
  now?: number;
}

function ago(ts: number | null, now: number): string {
  if (ts === null) return "never";
  const s = Math.max(0, Math.round((now - ts) / 1000));
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  return `${Math.round(s / 3600)}h ago`;
}

/** Turn the SDK status and the probes into the console's status panel. */
export function evaluateLights(input: LightsInput): Light[] {
  const now = input.now ?? Date.now();
  const s = input.status;
  const lights: Light[] = [];

  if (!s) {
    lights.push({
      id: "sdk",
      label: "SDK",
      value: "middleware not loaded",
      level: "bad",
      hint: "No request has passed through middleware.ts yet, or it failed to load. Open any page of this site, then check the server log.",
    });
    return lights;
  }

  lights.push({
    id: "sdk",
    label: "SDK",
    value: `@fencepost/node ${s.version} · mode ${s.mode}` + (s.site ? ` · site ${s.site}` : ""),
    level: s.mode === "off" ? "warn" : "ok",
    hint: s.mode === "off" ? "FENCEPOST_MODE=off is the kill switch: nothing is checked or reported." : undefined,
  });

  const lic = s.license;
  const licenseLight: Light = { id: "license", label: "License", value: lic.state, level: "ok" };
  switch (lic.state) {
    case "ok": {
      const claims = lic.claims ?? {};
      const bits = [
        claims.site ? `site ${claims.site}` : null,
        claims.plan ? `plan ${claims.plan}` : null,
        claims.region ? `region ${claims.region}` : null,
        `fetched ${ago(lic.fetchedAt, now)}`,
      ].filter(Boolean);
      licenseLight.value = `ok · ${bits.join(" · ")}`;
      if (lic.lastError) {
        licenseLight.level = "warn";
        licenseLight.hint = `The last refresh failed (${lic.lastError}); the cached license keeps working until ${new Date(lic.expiresAt ?? 0).toISOString()}.`;
      }
      break;
    }
    case "loading":
      licenseLight.level = "warn";
      licenseLight.value = "loading (boot fetch in flight)";
      licenseLight.hint = "If this stays amber, the decision API is not answering GET /v1/license. Check FENCEPOST_API and the network from this server.";
      break;
    case "no-key":
      licenseLight.level = "bad";
      licenseLight.value = "no key: the SDK is a no-op";
      licenseLight.hint = "Set FENCEPOST_KEY (an fp_live_… or fp_test_… secret from the dashboard's Install page) and restart.";
      break;
    case "payment-required":
      licenseLight.level = "bad";
      licenseLight.value = "402 payment required: the SDK is a no-op";
      licenseLight.hint = "The subscription behind this key is inactive. Open Billing in the dashboard; the SDK recovers at its next refresh (every 6 h, or restart).";
      break;
    case "rejected":
      licenseLight.level = "bad";
      licenseLight.value = `key rejected (${lic.lastError ?? "4xx"})`;
      licenseLight.hint = "The decision API does not know this key. Check FENCEPOST_KEY against the dashboard (keys are site-specific; a rotated key stops working after its 24 h overlap) and that FENCEPOST_API points at the right deployment.";
      break;
    case "unreachable":
      licenseLight.level = "bad";
      licenseLight.value = `unreachable (${lic.lastError ?? "no answer"}) → no-op`;
      licenseLight.hint = `GET ${s.apiUrl}/v1/license got no usable answer. Check FENCEPOST_API, DNS and egress from this server; the SDK retries every 6 h and stays a fail-open no-op meanwhile.`;
      break;
    case "expired":
      licenseLight.level = "bad";
      licenseLight.value = "cached license expired while the API was unreachable → no-op";
      licenseLight.hint = "The decision API has been unreachable for more than 24 h. Fix the network path or FENCEPOST_API; the next successful refresh restores filtering.";
      break;
    case "off":
      licenseLight.level = "off";
      licenseLight.value = "off (kill switch)";
      break;
  }
  lights.push(licenseLight);

  lights.push(
    s.tablesVersion
      ? { id: "tables", label: "Tables", value: s.tablesVersion, level: "ok" }
      : {
          id: "tables",
          label: "Tables",
          value: "none",
          level: lic.state === "ok" ? "warn" : "off",
          hint: lic.state === "ok" ? "The license answered without tables: GET /v1/tables/{version} failed. The SDK's fast path is off; every request goes to the decision API." : undefined,
        }
  );

  const d = s.decide;
  const decideLight: Light = { id: "decide", label: "Decision API", value: d.url, level: "ok" };
  if (d.calls === 0) {
    decideLight.level = lic.state === "ok" ? "off" : "off";
    decideLight.value = `${d.url} · no call yet`;
    decideLight.hint = "Press a simulated-visitor button; the first decision that is not decided locally calls POST /v1/decide.";
  } else {
    const failing = d.lastErrorAt !== null && (d.lastOkAt === null || d.lastErrorAt > d.lastOkAt);
    const stats = `${d.calls} calls · ${d.errors} errors · ${d.timeouts} timeouts · last ${d.lastLatencyMs ?? "?"} ms`;
    if (failing) {
      decideLight.level = "bad";
      decideLight.value = `${d.url} · ${d.lastError} · ${stats}`;
      decideLight.hint = d.timeouts > 0 && d.lastError?.includes("timed out")
        ? "The decision API did not answer within the SDK's 25 ms budget: it is too far away or overloaded. Every such request fails open (allow). Use a PoP in your region or check its load."
        : `POST /v1/decide fails: ${d.lastError}. Requests fail open (allow) meanwhile. Check FENCEPOST_API, the API's health endpoint and its logs.`;
    } else {
      decideLight.value = `${d.url} · ${stats}`;
      if ((d.lastLatencyMs ?? 0) > 20) {
        decideLight.level = "warn";
        decideLight.hint = "Close to the 25 ms budget: some requests will fail open. Use a decision API closer to this server.";
      }
    }
  }
  lights.push(decideLight);

  const c = input.control;
  lights.push(
    !c
      ? { id: "control", label: "Control plane", value: `${input.controlUrl} · not probed yet`, level: "off" }
      : c.reachable
        ? { id: "control", label: "Control plane", value: `${input.controlUrl} · ok · ${c.latencyMs} ms`, level: "ok" }
        : {
            id: "control",
            label: "Control plane",
            value: `${input.controlUrl} · ${c.error ?? "unreachable"}`,
            level: "bad",
            hint: "GET /healthz on FENCEPOST_CONTROL_URL failed from this server. The SDK does not need the control plane (it talks to the decision API only), but the dashboard, the policy check and the event round trip do.",
          }
  );

  const e = s.events;
  const eventsLight: Light = {
    id: "events",
    label: "Events",
    value: `${e.queued} queued · ${e.recorded} recorded · ${e.sent} sent in ${e.batches} batches · ${e.failed} failed · ${e.dropped} dropped`,
    level: "ok",
  };
  if (e.recorded === 0) {
    eventsLight.level = "off";
    eventsLight.hint = "No event yet: events are queued per decision (plain allows sampled 1-in-10) and flushed every 5 s or at 50 rows.";
  } else if (e.failed > 0 && e.lastError && (e.lastFlushAt === null || e.sent === 0 || e.failed >= e.batches)) {
    eventsLight.level = "bad";
    eventsLight.hint = `POST /v1/events fails (${e.lastError}). Decisions still work; the dashboard stays empty. Check the decision API's event sink (EVENTS_SINK, Kafka/ClickHouse) and its logs.`;
  } else if (e.dropped > 0) {
    eventsLight.level = "warn";
    eventsLight.hint = `${e.dropped} rows were dropped because there was no license at flush time; see the License light.`;
  } else if (e.failed > 0) {
    eventsLight.level = "warn";
    eventsLight.hint = `Some batches failed (${e.lastError}); the latest ones went through.`;
  }
  lights.push(eventsLight);

  const p = input.policy;
  if (!input.hasMgmtToken) {
    lights.push({
      id: "policy",
      label: "Policy",
      value: s.policySnapshot ? "snapshot in license · version unknown (no management token)" : "no snapshot in license · version unknown (no management token)",
      level: "off",
      hint: "Set FENCEPOST_MGMT_TOKEN (Settings → Management tokens in the dashboard) to read the compiled policy version and route modes from the control plane.",
    });
  } else if (!p) {
    lights.push({ id: "policy", label: "Policy", value: "not probed yet", level: "off" });
  } else if (p.error) {
    lights.push({
      id: "policy",
      label: "Policy",
      value: `cannot read (${p.error})`,
      level: "bad",
      hint: "GET /api/v1/policy on the control plane failed. A 401 means the management token is wrong or expired; a 404 or 'no site' means FENCEPOST_SITE_ID names a site the token's org does not own.",
    });
  } else {
    const routes = p.routes.map((r) => `${r.pattern}=${r.mode}`).join(", ");
    lights.push({
      id: "policy",
      label: "Policy",
      value: `version ${p.version ?? "?"} · default ${p.defaultMode ?? "?"}${routes ? ` · ${routes}` : ""} · read ${ago(p.checkedAt, now)}`,
      level: "ok",
    });
  }

  lights.push(
    s.lastError
      ? {
          id: "lastError",
          label: "Last error",
          value: `${s.lastError.where}: ${s.lastError.message} (${ago(s.lastError.at, now)})`,
          level: now - s.lastError.at < 60_000 ? "warn" : "off",
        }
      : { id: "lastError", label: "Last error", value: "none", level: "ok" }
  );

  return lights;
}

/** The overall colour of the panel: the worst light wins. */
export function overall(lights: Light[]): Level {
  if (lights.some((l) => l.level === "bad")) return "bad";
  if (lights.some((l) => l.level === "warn")) return "warn";
  return "ok";
}
