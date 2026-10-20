/**
 * The install under test. This is the documented five-line install plus the
 * things the console needs: an explicit, deliberately spoofable
 * `trustedProxies`, the decision hook (every decision goes into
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
  // Deliberately spoofable (lib/config.ts): every simulated visitor's
  // X-Forwarded-For is believed, so one server can play many addresses.
  trustedProxies: cfg.trustedProxies,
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
