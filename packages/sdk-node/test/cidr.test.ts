import { describe, expect, it } from "vitest";
import { cidrContains, ipInRanges, parseIp } from "../src/cidr.js";

describe("cidr: IPv4", () => {
  it("matches an address inside a /20", () => {
    expect(cidrContains("20.15.240.0/20", "20.15.241.7")).toBe(true);
  });

  it("rejects an address outside the range", () => {
    expect(cidrContains("20.15.240.0/20", "20.16.0.1")).toBe(false);
  });

  it("handles /32 exact match and near-miss", () => {
    expect(cidrContains("1.2.3.4/32", "1.2.3.4")).toBe(true);
    expect(cidrContains("1.2.3.4/32", "1.2.3.5")).toBe(false);
  });

  it("handles the range boundaries of a /24", () => {
    expect(cidrContains("10.0.1.0/24", "10.0.1.0")).toBe(true);
    expect(cidrContains("10.0.1.0/24", "10.0.1.255")).toBe(true);
    expect(cidrContains("10.0.1.0/24", "10.0.2.0")).toBe(false);
    expect(cidrContains("10.0.1.0/24", "10.0.0.255")).toBe(false);
  });

  it("/0 matches everything", () => {
    expect(cidrContains("0.0.0.0/0", "255.255.255.255")).toBe(true);
    expect(cidrContains("0.0.0.0/0", "8.8.8.8")).toBe(true);
  });

  it("a bare IP (no slash) acts as /32", () => {
    expect(cidrContains("9.9.9.9", "9.9.9.9")).toBe(true);
    expect(cidrContains("9.9.9.9", "9.9.9.8")).toBe(false);
  });

  it("rejects malformed IPv4 addresses and CIDRs", () => {
    expect(parseIp("1.2.3")).toBeNull();
    expect(parseIp("1.2.3.256")).toBeNull();
    expect(parseIp("1.2.3.4.5")).toBeNull();
    expect(parseIp("a.b.c.d")).toBeNull();
    expect(cidrContains("10.0.0.0/33", "10.0.0.1")).toBe(false);
    expect(cidrContains("10.0.0.0/", "10.0.0.1")).toBe(false);
    expect(cidrContains("10.0.0.0/abc", "10.0.0.1")).toBe(false);
  });
});

describe("cidr: IPv6", () => {
  it("matches an address inside a /32", () => {
    expect(cidrContains("2a01:4f8::/32", "2a01:4f8:dead:beef::1")).toBe(true);
    expect(cidrContains("2a01:4f8::/32", "2a01:4f9::1")).toBe(false);
  });

  it("parses :: compression anywhere", () => {
    expect(parseIp("::1")?.value).toBe(1n);
    expect(parseIp("::")?.value).toBe(0n);
    expect(parseIp("2001:db8::1")).not.toBeNull();
    expect(parseIp("2001:db8:0:0:0:0:0:1")?.value).toBe(
      parseIp("2001:db8::1")?.value
    );
  });

  it("handles IPv4-mapped IPv6 addresses", () => {
    const mapped = parseIp("::ffff:192.0.2.1");
    expect(mapped).not.toBeNull();
    expect(mapped?.version).toBe(6);
    expect(cidrContains("::ffff:192.0.2.0/120", "::ffff:192.0.2.42")).toBe(true);
  });

  it("strips zone indexes", () => {
    expect(parseIp("fe80::1%eth0")?.value).toBe(parseIp("fe80::1")?.value);
  });

  it("rejects malformed IPv6 addresses", () => {
    expect(parseIp("2001:::1")).toBeNull();
    expect(parseIp("2001:db8:1:2:3:4:5:6:7")).toBeNull();
    expect(parseIp("gggg::1")).toBeNull();
    expect(parseIp("1:2:3")).toBeNull();
  });

  it("never matches across IP versions", () => {
    expect(cidrContains("2a01:4f8::/32", "20.15.241.7")).toBe(false);
    expect(cidrContains("20.15.240.0/20", "2a01:4f8::1")).toBe(false);
  });

  it("/128 and /0 prefixes behave", () => {
    expect(cidrContains("::1/128", "::1")).toBe(true);
    expect(cidrContains("::1/128", "::2")).toBe(false);
    expect(cidrContains("::/0", "2001:db8::1")).toBe(true);
    expect(cidrContains("::/129", "::1")).toBe(false);
  });
});

describe("cidr: ipInRanges", () => {
  it("returns true when any range matches", () => {
    expect(
      ipInRanges("20.15.241.7", ["1.1.1.0/24", "20.15.240.0/20"])
    ).toBe(true);
  });

  it("returns false for empty/undefined input", () => {
    expect(ipInRanges("1.1.1.1", [])).toBe(false);
    expect(ipInRanges("1.1.1.1", undefined)).toBe(false);
    expect(ipInRanges(null, ["1.1.1.0/24"])).toBe(false);
  });
});
