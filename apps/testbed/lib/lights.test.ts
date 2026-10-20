import { describe, expect, it } from "vitest";
import type { FencepostStatus } from "@fencepost/node";
import { evaluateLights, overall } from "./lights";

function status(over: Partial<FencepostStatus> = {}, license: Partial<FencepostStatus["license"]> = {}): FencepostStatus {
  return {
    version: "0.1.0",
    mode: "monitor",
    apiUrl: "http://decide:8080",
    site: null,
    license: {
      state: "ok",
      claims: { site: "site_1", plan: "growth", region: "eu" },
      fetchedAt: 1000,
      expiresAt: 100_000_000,
      lastAttemptAt: 1000,
      lastError: null,
      ...license,
    },
    tablesVersion: "v2026.10.14.1-simlab",
    policySnapshot: false,
    decide: { url: "http://decide:8080/v1/decide", calls: 3, errors: 0, timeouts: 0, lastLatencyMs: 4, lastOkAt: 5000, lastError: null, lastErrorAt: null },
    events: { queued: 1, recorded: 4, sent: 3, batches: 1, failed: 0, dropped: 0, lastFlushAt: 4000, lastError: null },
    keepAlive: { state: "on", reason: null, intervalMs: 300_000, sent: 0, failed: 0, lastSentAt: null, lastOkAt: null, lastError: null },
    decisions: { fastpath: 0, cache: 0, api: 3, error: 0, noop: 0, bypass: 1, off: 0 },
    lastError: null,
    ...over,
  };
}

const base = { controlUrl: "http://control:8000", hasMgmtToken: false, now: 10_000, policy: null };
const byId = (lights: ReturnType<typeof evaluateLights>) => Object.fromEntries(lights.map((l) => [l.id, l]));

describe("status lights", () => {
  it("is all green for a healthy install", () => {
    const lights = evaluateLights({ ...base, status: status(), control: { reachable: true, latencyMs: 3, error: null, checkedAt: 9000 } });
    const l = byId(lights);
    expect(l.sdk!.level).toBe("ok");
    expect(l.license!.level).toBe("ok");
    expect(l.license!.value).toContain("site site_1");
    expect(l.tables!.level).toBe("ok");
    expect(l.decide!.level).toBe("ok");
    expect(l.decide!.value).toContain("3 calls");
    expect(l.control!.level).toBe("ok");
    expect(l.events!.level).toBe("ok");
    expect(l.policy!.level).toBe("off"); // no token: unknown, not a failure
    expect(l.lastError!.level).toBe("ok");
    expect(overall(lights)).toBe("ok");
  });

  it("says what to do for each license state", () => {
    const cases: Array<[FencepostStatus["license"]["state"], string]> = [
      ["no-key", "FENCEPOST_KEY"],
      ["payment-required", "Billing"],
      ["rejected", "FENCEPOST_KEY"],
      ["unreachable", "FENCEPOST_API"],
      ["expired", "24 h"],
    ];
    for (const [state, word] of cases) {
      const l = byId(evaluateLights({ ...base, status: status({}, { state, lastError: "license fetch failed: 401" }), control: null }));
      expect(l.license!.level, state).toBe("bad");
      expect(l.license!.hint, state).toContain(word);
    }
    const loading = byId(evaluateLights({ ...base, status: status({}, { state: "loading" }), control: null }));
    expect(loading.license!.level).toBe("warn");
    const off = byId(evaluateLights({ ...base, status: status({ mode: "off" }, { state: "off" }), control: null }));
    expect(off.license!.level).toBe("off");
    expect(off.sdk!.level).toBe("warn");
  });

  it("turns the decide light red on errors, amber on slow answers, and names timeouts", () => {
    const err = byId(
      evaluateLights({
        ...base,
        status: status({ decide: { url: "u", calls: 2, errors: 1, timeouts: 0, lastLatencyMs: 2, lastOkAt: 100, lastError: "decide returned HTTP 503", lastErrorAt: 200 } }),
        control: null,
      })
    );
    expect(err.decide!.level).toBe("bad");
    expect(err.decide!.hint).toContain("503");
    const timeout = byId(
      evaluateLights({
        ...base,
        status: status({ decide: { url: "u", calls: 2, errors: 1, timeouts: 1, lastLatencyMs: 26, lastOkAt: 100, lastError: "decide timed out after 25 ms", lastErrorAt: 200 } }),
        control: null,
      })
    );
    expect(timeout.decide!.level).toBe("bad");
    expect(timeout.decide!.hint).toContain("25 ms");
    const recovered = byId(
      evaluateLights({
        ...base,
        status: status({ decide: { url: "u", calls: 3, errors: 1, timeouts: 0, lastLatencyMs: 22, lastOkAt: 300, lastError: "x", lastErrorAt: 200 } }),
        control: null,
      })
    );
    expect(recovered.decide!.level).toBe("warn");
    const idle = byId(evaluateLights({ ...base, status: status({ decide: { url: "u", calls: 0, errors: 0, timeouts: 0, lastLatencyMs: null, lastOkAt: null, lastError: null, lastErrorAt: null } }), control: null }));
    expect(idle.decide!.level).toBe("off");
  });

  it("reports the control plane, events and policy probes", () => {
    const l = byId(
      evaluateLights({
        ...base,
        hasMgmtToken: true,
        status: status({ events: { queued: 0, recorded: 5, sent: 0, batches: 2, failed: 2, dropped: 0, lastFlushAt: 9000, lastError: "events batch rejected: HTTP 500" } }),
        control: { reachable: false, latencyMs: null, error: "fetch failed: ECONNREFUSED", checkedAt: 9000 },
        policy: { version: 3, defaultMode: "monitor", routes: [{ pattern: "/blog/*", mode: "enforce" }], error: null, checkedAt: 9000 },
      })
    );
    expect(l.control!.level).toBe("bad");
    expect(l.control!.hint).toContain("FENCEPOST_CONTROL_URL");
    expect(l.events!.level).toBe("bad");
    expect(l.events!.hint).toContain("HTTP 500");
    expect(l.policy!.level).toBe("ok");
    expect(l.policy!.value).toContain("version 3");
    expect(l.policy!.value).toContain("/blog/*=enforce");
    const bad = byId(evaluateLights({ ...base, hasMgmtToken: true, status: status(), control: null, policy: { version: null, defaultMode: null, routes: [], error: "HTTP 401", checkedAt: 9000 } }));
    expect(bad.policy!.level).toBe("bad");
    expect(bad.policy!.hint).toContain("401");
    const dropped = byId(evaluateLights({ ...base, status: status({ events: { queued: 0, recorded: 5, sent: 3, batches: 1, failed: 0, dropped: 2, lastFlushAt: 9000, lastError: null } }), control: null }));
    expect(dropped.events!.level).toBe("warn");
  });

  it("shows the last error as amber while fresh, grey when old, and a missing middleware as red", () => {
    const fresh = byId(evaluateLights({ ...base, status: status({ lastError: { at: 9500, where: "decide", message: "boom" } }), control: null }));
    expect(fresh.lastError!.level).toBe("warn");
    expect(fresh.lastError!.value).toContain("decide: boom");
    const old = byId(evaluateLights({ ...base, now: 200_000, status: status({ lastError: { at: 100, where: "events", message: "boom" } }), control: null }));
    expect(old.lastError!.level).toBe("off");
    const none = evaluateLights({ ...base, status: null, control: null });
    expect(none).toHaveLength(1);
    expect(none[0]!.level).toBe("bad");
    expect(overall(none)).toBe("bad");
  });
});
