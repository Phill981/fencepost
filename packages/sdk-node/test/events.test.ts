import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EventReporter, type FencepostEvent } from "../src/events.js";

function makeEvent(overrides: Partial<FencepostEvent> = {}): FencepostEvent {
  return {
    rid: "RID",
    ts: Date.now(),
    ip: "1.2.3.4",
    ua: "ua",
    path: "/",
    method: "GET",
    verdict: "block",
    source: "api",
    mode: "enforce",
    ...overrides,
  };
}

function makeSink() {
  const bodies: { events: FencepostEvent[] }[] = [];
  const fetchImpl = (async (_url: string | URL | Request, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)));
    return new Response("{}", { status: 200 });
  }) as typeof fetch;
  return { bodies, fetchImpl };
}

describe("events", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("records every non-allow event", () => {
    const sink = makeSink();
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      fetchImpl: sink.fetchImpl,
    });
    for (const verdict of ["block", "limit", "tarpit", "cache"] as const) {
      r.record(makeEvent({ verdict }));
    }
    r.flush();
    expect(sink.bodies).toHaveLength(1);
    expect(sink.bodies[0]?.events).toHaveLength(4);
    r.close();
  });

  it("samples allow events 1-in-10", () => {
    const sink = makeSink();
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      fetchImpl: sink.fetchImpl,
    });
    for (let i = 0; i < 30; i++) r.record(makeEvent({ verdict: "allow" }));
    r.flush();
    expect(sink.bodies[0]?.events).toHaveLength(3); // allows #1, #11, #21
    r.close();
  });

  it("always keeps flagged allows", () => {
    const sink = makeSink();
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      fetchImpl: sink.fetchImpl,
    });
    for (let i = 0; i < 5; i++)
      r.record(makeEvent({ verdict: "allow", flagged: true }));
    r.flush();
    expect(sink.bodies[0]?.events).toHaveLength(5);
    r.close();
  });

  it("flushes automatically at 50 queued events", () => {
    const sink = makeSink();
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      fetchImpl: sink.fetchImpl,
    });
    for (let i = 0; i < 50; i++) r.record(makeEvent());
    expect(sink.bodies).toHaveLength(1);
    expect(sink.bodies[0]?.events).toHaveLength(50);
    r.close();
  });

  it("flushes on the 5 s interval", () => {
    const sink = makeSink();
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      fetchImpl: sink.fetchImpl,
    });
    r.record(makeEvent());
    expect(sink.bodies).toHaveLength(0);
    vi.advanceTimersByTime(5_000);
    expect(sink.bodies).toHaveLength(1);
    r.close();
  });

  it("never throws when the events endpoint fails", async () => {
    const failing = (async () => {
      throw new Error("network down");
    }) as unknown as typeof fetch;
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      fetchImpl: failing,
    });
    r.record(makeEvent());
    expect(() => r.flush()).not.toThrow();
    await vi.runOnlyPendingTimersAsync();
    r.close();
  });

  it("drops events silently when there is no jwt", () => {
    const sink = makeSink();
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => null,
      fetchImpl: sink.fetchImpl,
    });
    r.record(makeEvent());
    r.flush();
    expect(sink.bodies).toHaveLength(0);
    r.close();
  });

  it("close() flushes remaining events and stops recording", () => {
    const sink = makeSink();
    const r = new EventReporter({
      apiUrl: "https://api.test",
      getJwt: () => "jwt",
      fetchImpl: sink.fetchImpl,
    });
    r.record(makeEvent());
    r.close();
    expect(sink.bodies).toHaveLength(1);
    r.record(makeEvent());
    r.flush();
    expect(sink.bodies).toHaveLength(1); // nothing new after close
  });
});
