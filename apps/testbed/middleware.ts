/**
 * The install under test. This is the documented five-line install plus the
 * two things the console needs: the decision hook (every decision goes into
 * the ring buffer) and the status handle.
 */
import { fencepost } from "@fencepost/node/next";
import { config as testbed } from "./lib/config";
import { record, registry } from "./lib/registry";

const cfg = testbed();

const middleware = fencepost({
  key: cfg.key,
  apiUrl: cfg.apiUrl,
  mode: cfg.mode,
  routes: cfg.routes,
  onError: cfg.onError,
  onDecision: record,
});

registry().sdk = middleware;

export default middleware;

export const config = {
  // Everything except Next's own assets and the console's polling routes,
  // so static assets under /assets count towards the asset ratio.
  matcher: ["/((?!_next/|api/testbed/|favicon.ico).*)"],
  // The console's route handlers read the ring buffer and status this
  // module writes; that needs one Node.js process, not the edge sandbox.
  runtime: "nodejs",
};
