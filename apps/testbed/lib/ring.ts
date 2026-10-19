/**
 * Fixed-capacity ring buffer. `toArray()` returns newest first; `since(seq)`
 * returns the entries pushed after a sequence number (what the console
 * polls with). Sequence numbers start at 1 and never repeat.
 */
export interface Sequenced {
  seq: number;
}

export class RingBuffer<T extends Sequenced> {
  private readonly slots: Array<T | undefined>;
  private next = 0;
  private count = 0;
  private lastSeq = 0;

  constructor(readonly capacity: number) {
    if (!Number.isInteger(capacity) || capacity <= 0) {
      throw new Error("RingBuffer capacity must be a positive integer");
    }
    this.slots = new Array<T | undefined>(capacity);
  }

  /** Assign the next sequence number and store the entry. Returns the entry. */
  push(entry: Omit<T, "seq">): T {
    const stored = { ...entry, seq: ++this.lastSeq } as T;
    this.slots[this.next] = stored;
    this.next = (this.next + 1) % this.capacity;
    if (this.count < this.capacity) this.count += 1;
    return stored;
  }

  get size(): number {
    return this.count;
  }

  get latestSeq(): number {
    return this.lastSeq;
  }

  /** Newest first. */
  toArray(): T[] {
    const out: T[] = [];
    for (let i = 1; i <= this.count; i++) {
      const idx = (this.next - i + this.capacity) % this.capacity;
      const v = this.slots[idx];
      if (v !== undefined) out.push(v);
    }
    return out;
  }

  /** Entries with seq > since, newest first. */
  since(seq: number): T[] {
    return this.toArray().filter((e) => e.seq > seq);
  }

  clear(): void {
    this.slots.fill(undefined);
    this.next = 0;
    this.count = 0;
  }
}
