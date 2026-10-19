import { POSTS } from "@/lib/content";

/** llms.txt pass-through: what an AI agent is told about this site. */
export function GET() {
  const body = [
    "# Fencepost testbed",
    "",
    "> A site with the Fencepost middleware installed. Every request is scored; crawlers get the policy's verdict.",
    "",
    "## Posts",
    ...POSTS.map((p) => `- [${p.title}](/blog/${p.slug}): ${p.excerpt}`),
    "",
  ].join("\n");
  return new Response(body, { headers: { "content-type": "text/plain; charset=utf-8" } });
}
