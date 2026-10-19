import Link from "next/link";
import { POSTS } from "@/lib/content";

export default function Blog() {
  return (
    <main className="page post">
      <h1>Blog</h1>
      <p className="lead">The enforced route of the seeded Demo Site policy (<code>/blog/*</code>): verified AI-training crawlers get blocked here once the route is in enforce.</p>
      <div className="hero" role="img" aria-label="decorative" />
      <ul>
        {POSTS.map((p) => (
          <li key={p.slug}>
            <Link href={`/blog/${p.slug}`}>{p.title}</Link> <span className="note">{p.date}</span>
            <div className="note">{p.excerpt}</div>
          </li>
        ))}
      </ul>
    </main>
  );
}
