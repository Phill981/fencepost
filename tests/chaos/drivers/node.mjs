// Chaos driver for @fencepost/node: one JSON request per stdin line through
// fp.handle(), one JSON result per stdout line (see ../README.md).
//   node node.mjs <path to packages/sdk-node/dist/index.js> <api url>
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";

const [, , sdkPath, apiUrl] = process.argv;
const { createFencepost } = await import(pathToFileURL(sdkPath).href);
const envMs = (name) => (process.env[name] ? Number(process.env[name]) : undefined);
const fp = createFencepost({
  key: "fp_test_chaos",
  apiUrl,
  mode: "enforce",
  onError: "allow",
  keepAliveMs: envMs("CHAOS_KEEPALIVE_MS"),
  licenseRetryMs: envMs("CHAOS_LICENSE_RETRY_MS"),
  licenseTimeoutMs: envMs("CHAOS_LICENSE_TIMEOUT_MS"),
});
const out = (o) => process.stdout.write(JSON.stringify(o) + "\n");
out({ ready: true });

const rl = createInterface({ input: process.stdin });
for await (const line of rl) {
  const req = JSON.parse(line);
  const t = performance.now();
  let res;
  try {
    const d = await fp.handle({
      ip: req.ip,
      method: "GET",
      path: "/blog/post",
      headers: { "user-agent": req.ua, accept: "text/html", host: "shop.example" },
    });
    res = { passed: d.plan.kind === "pass", source: d.source, verdict: d.verdict };
  } catch (err) {
    res = { passed: false, err: String(err) };
  }
  out({ id: req.id, ms: performance.now() - t, ...res });
}
fp.close();
