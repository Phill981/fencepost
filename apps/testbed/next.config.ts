import type { NextConfig } from "next";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));

const nextConfig: NextConfig = {
  // Standalone output for the lab image; the tracing root is the pnpm
  // workspace so the workspace SDK ends up in the bundle.
  output: "standalone",
  outputFileTracingRoot: path.join(here, "../../"),
  reactStrictMode: true,
  poweredByHeader: false,
  async rewrites() {
    // The honeypot path: the decision API's embedded default list contains
    // /wp-login.php. The middleware sees the original path (rewrites run
    // after it), the page explains what happened.
    return [{ source: "/wp-login.php", destination: "/honeypot" }];
  },
};

export default nextConfig;
