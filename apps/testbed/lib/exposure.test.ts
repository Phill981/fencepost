import net from "node:net";
import { afterEach, describe, expect, it } from "vitest";
import { exposureProblem, isLoopback } from "./exposure";
import { listeningAddresses } from "./exposure-node";

describe("exposure guard", () => {
  it("runs on loopback with a test key", () => {
    expect(exposureProblem({ FENCEPOST_KEY: "fp_test_dev" }, ["127.0.0.1"])).toBeNull();
    expect(exposureProblem({}, ["::1"])).toBeNull();
    expect(exposureProblem({}, [])).toBeNull();
  });

  it("refuses a live key", () => {
    expect(exposureProblem({ FENCEPOST_KEY: "fp_live_abc" }, ["127.0.0.1"])).toMatch(/live key/);
  });

  it("refuses every interface and LAN addresses", () => {
    expect(exposureProblem({}, ["::"])).toMatch(/::/);
    expect(exposureProblem({}, ["0.0.0.0"])).toMatch(/0\.0\.0\.0/);
    expect(exposureProblem({}, ["127.0.0.1", "192.168.1.5"])).toMatch(/192\.168\.1\.5/);
  });

  it("TESTBED_ALLOW_PUBLIC=1 makes the exposure deliberate", () => {
    expect(exposureProblem({ TESTBED_ALLOW_PUBLIC: "1", FENCEPOST_KEY: "fp_live_abc" }, ["0.0.0.0"])).toBeNull();
  });

  it("knows the loopback spellings", () => {
    for (const a of ["127.0.0.1", "127.1.2.3", "::1", "[::1]", "localhost", "::ffff:127.0.0.1"]) {
      expect(isLoopback(a)).toBe(true);
    }
    for (const a of ["0.0.0.0", "::", "10.0.0.1", "128.0.0.1"]) expect(isLoopback(a)).toBe(false);
  });
});

describe("listening addresses", () => {
  const servers: net.Server[] = [];
  afterEach(() => {
    for (const s of servers.splice(0)) s.close();
  });

  it("sees what this process listens on", async () => {
    const s = net.createServer();
    servers.push(s);
    await new Promise<void>((resolve) => s.listen(0, "127.0.0.1", resolve));
    expect(listeningAddresses()).toContain("127.0.0.1");
  });
});
