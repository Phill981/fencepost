import { exposureProblem } from "./exposure";

interface ServerLike {
  listening?: boolean;
  address?: () => unknown;
}

/**
 * Addresses this process listens on: Node keeps its servers as active
 * handles (duck-typed, so the edge bundle of instrumentation.ts needs no
 * node: import).
 */
export function listeningAddresses(): string[] {
  const handles =
    (process as unknown as { _getActiveHandles?: () => unknown[] })._getActiveHandles?.() ?? [];
  const out: string[] = [];
  for (const h of handles as ServerLike[]) {
    if (!h || h.listening !== true || typeof h.address !== "function") continue;
    const a = h.address();
    if (a && typeof a === "object" && typeof (a as { address?: unknown }).address === "string") {
      out.push((a as { address: string }).address);
    }
  }
  return out;
}

/**
 * Checks once the server listens (instrumentation can run before listen()),
 * and exits the process when the testbed must not run.
 */
export function enforceExposure(timeoutMs = 15_000, intervalMs = 200): void {
  const stop = (problem: string) => {
    console.error(`[testbed] ${problem}`);
    process.exit(1);
  };
  const early = exposureProblem(process.env, []);
  if (early) stop(early);
  const started = Date.now();
  const timer = setInterval(() => {
    const addresses = listeningAddresses();
    if (addresses.length === 0 && Date.now() - started < timeoutMs) return;
    clearInterval(timer);
    if (addresses.length === 0) {
      console.warn("[testbed] could not see the listen address; make sure it is 127.0.0.1");
      return;
    }
    const problem = exposureProblem(process.env, addresses);
    if (problem) stop(problem);
  }, intervalMs);
  timer.unref();
}
