/**
 * Pass-through: a plain robots.txt the middleware sees like any other
 * request (no verdict is ever enforced on it by the policy, but the decision
 * is recorded). The dashboard can generate Disallow lines per blocked
 * family; this file is the site's own.
 */
export function GET() {
  const body = ["User-agent: *", "Allow: /", "Disallow: /api/testbed/", "", "Sitemap: /rss.xml", ""].join("\n");
  return new Response(body, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
