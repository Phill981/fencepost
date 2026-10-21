/**
 * The testbed is a local tool: it believes every X-Forwarded-For (the
 * simulated visitors need that), its console API shows raw IPs and user
 * agents, and anyone who can reach it can fire simulated traffic at the
 * decision API under the configured key. So it refuses to run with a live
 * key or on a non-loopback address unless TESTBED_ALLOW_PUBLIC=1 says the
 * exposure is deliberate (the sim lab's container, a private network).
 */

const LOOPBACK = /^(localhost|127(\.\d{1,3}){3}|::1|::ffff:127(\.\d{1,3}){3})$/i;

export function isLoopback(address: string): boolean {
  return LOOPBACK.test(address.replace(/^\[|\]$/g, ""));
}

/**
 * Why the testbed must not run, or null when it may. `addresses` are the
 * addresses the server actually listens on ("0.0.0.0" / "::" = every
 * interface, which is what `next dev` and `next start` do without -H).
 */
export function exposureProblem(
  env: Record<string, string | undefined>,
  addresses: readonly string[]
): string | null {
  if ((env.TESTBED_ALLOW_PUBLIC ?? "").trim() === "1") return null;
  const key = (env.FENCEPOST_KEY ?? "").trim();
  if (key.startsWith("fp_live_")) {
    return (
      "refusing to run with a live key (fp_live_…): the testbed spoofs visitor addresses " +
      "and fires simulated traffic under its key. Use a test key, or set TESTBED_ALLOW_PUBLIC=1."
    );
  }
  const exposed = addresses.find((a) => !isLoopback(a));
  if (exposed !== undefined) {
    return (
      `refusing to listen on ${exposed.includes(":") ? `[${exposed}]` : exposed}: the console API shows raw IPs and user agents and lets ` +
      "anyone trigger simulated traffic. Bind to 127.0.0.1 (next dev/start -H 127.0.0.1), or set " +
      "TESTBED_ALLOW_PUBLIC=1 on a network you control."
    );
  }
  return null;
}
