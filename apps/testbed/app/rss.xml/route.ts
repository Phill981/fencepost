import { POSTS } from "@/lib/content";

export function GET(request: Request) {
  const origin = new URL(request.url).origin;
  const items = POSTS.map(
    (p) => `  <item><title>${p.title}</title><link>${origin}/blog/${p.slug}</link><pubDate>${new Date(p.date).toUTCString()}</pubDate><description>${p.excerpt}</description></item>`
  ).join("\n");
  const xml = `<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel><title>Fencepost testbed</title><link>${origin}</link><description>Posts that exist to be crawled.</description>\n${items}\n</channel></rss>\n`;
  return new Response(xml, { headers: { "content-type": "application/rss+xml; charset=utf-8" } });
}
