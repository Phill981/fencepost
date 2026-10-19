import { describe, expect, it } from "vitest";
import { RingBuffer } from "./ring";

interface Entry {
  seq: number;
  v: string;
}

describe("RingBuffer", () => {
  it("keeps the last N entries, newest first, with increasing sequence numbers", () => {
    const ring = new RingBuffer<Entry>(3);
    expect(ring.size).toBe(0);
    expect(ring.toArray()).toEqual([]);
    const a = ring.push({ v: "a" });
    expect(a.seq).toBe(1);
    ring.push({ v: "b" });
    ring.push({ v: "c" });
    expect(ring.size).toBe(3);
    expect(ring.toArray().map((e) => e.v)).toEqual(["c", "b", "a"]);
    ring.push({ v: "d" });
    ring.push({ v: "e" });
    expect(ring.size).toBe(3);
    expect(ring.toArray().map((e) => `${e.seq}${e.v}`)).toEqual(["5e", "4d", "3c"]);
    expect(ring.latestSeq).toBe(5);
  });

  it("since() returns only entries after a sequence number", () => {
    const ring = new RingBuffer<Entry>(50);
    for (let i = 0; i < 10; i++) ring.push({ v: String(i) });
    expect(ring.since(7).map((e) => e.seq)).toEqual([10, 9, 8]);
    expect(ring.since(10)).toEqual([]);
    expect(ring.since(0)).toHaveLength(10);
  });

  it("clear() empties the buffer but keeps numbering", () => {
    const ring = new RingBuffer<Entry>(2);
    ring.push({ v: "a" });
    ring.clear();
    expect(ring.size).toBe(0);
    expect(ring.push({ v: "b" }).seq).toBe(2);
  });

  it("refuses a non-positive capacity", () => {
    expect(() => new RingBuffer<Entry>(0)).toThrow();
  });
});
