/**
 * Runs once when the server starts: the exposure guard (lib/exposure.ts)
 * stops a testbed that is reachable from outside or holds a live key.
 */
export async function register(): Promise<void> {
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { enforceExposure } = await import("./lib/exposure-node");
    enforceExposure();
  }
}
