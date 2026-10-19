import { describe, expect, it } from "vitest";
import type { Decision, DecisionContext } from "@fencepost/node";
import { RING_CAPACITY, record, registry, toRecord } from "./registry";

const ctx: DecisionContext = {
  path: "/blog/a",
  method: "GET",
  ip: "203.0.113.9",
  ua: "GPTBot/1.2",
  latencyMs: 7,
  decideLatencyMs: 3,
};

function decision(over: Partial<Decision> = {}): Decision {
  return {
    verdict: "block",
    requestId: "01TEST",
    mode: "enforce",
    enforced: true,
    source: "api",
    plan: {
      kind: "respond",
      status: 403,
      headers: { "x-fencepost-request-id": "01TEST" },
      body: "Access denied.\n",
    },
    score: 90,
    family: "openai:gptbot",
    verified: true,
    reason: "policy:route:/blog/*:ai_training",
    ttl: 60,
    ...over,
  };
}

describe("decision records", () => {
  it("flattens a decision and its context, dropping the response body", () => {
    const r = toRecord(decision(), ctx);
    expect(r).toMatchObject({
      requestId: "01TEST",
      path: "/blog/a",
      ua: "GPTBot/1.2",
      ip: "203.0.113.9",
      family: "openai:gptbot",
      verified: true,
      score: 90,
      verdict: "block",
      source: "api",
      mode: "enforce",
      enforced: true,
      sent: 403,
      latencyMs: 7,
      decideLatencyMs: 3,
      flagged: false,
      charged: null,
      challenge: false,
      reason: "policy:route:/blog/*:ai_training",
      ttl: 60,
    });
    expect(JSON.stringify(r)).not.toContain("Access denied");
    expect(r.decision.plan.bodyBytes).toBe(15);
  });

  it("marks passes, challenges, flags and charges", () => {
    const pass = toRecord(
      decision({ verdict: "allow", enforced: false, plan: { kind: "pass", headers: {} }, score: undefined, family: null, verified: undefined }),
      { ...ctx, decideLatencyMs: undefined }
    );
    expect(pass.sent).toBeNull();
    expect(pass.score).toBeNull();
    expect(pass.verified).toBeNull();
    expect(pass.decideLatencyMs).toBeNull();
    const challenge = toRecord(decision({ reason: "challenge", plan: { kind: "respond", status: 200, headers: {}, body: "<html>" } }), ctx);
    expect(challenge.challenge).toBe(true);
    expect(challenge.sent).toBe(200);
    const flagged = toRecord(decision({ flagged: true, charged: true }), ctx);
    expect(flagged.flagged).toBe(true);
    expect(flagged.charged).toBe(true);
  });

  it("keeps the last 50 decisions in a process-wide registry", () => {
    const reg = registry();
    expect(registry()).toBe(reg);
    reg.ring.clear();
    for (let i = 0; i < 60; i++) record(decision(), { ...ctx, path: `/p/${i}` });
    expect(reg.ring.size).toBe(RING_CAPACITY);
    expect(reg.ring.toArray()[0]!.path).toBe("/p/59");
  });
});
