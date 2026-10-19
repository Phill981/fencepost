import Link from "next/link";
import { notFound } from "next/navigation";
import { POSTS, findPost } from "@/lib/content";

export function generateStaticParams() {
  return POSTS.map((p) => ({ slug: p.slug }));
}

export default async function Post({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const post = findPost(slug);
  if (!post) notFound();
  return (
    <main className="page post">
      <p><Link href="/blog">← Blog</Link></p>
      <h1>{post.title}</h1>
      <p className="note">{post.date}</p>
      <img src="/assets/logo.svg" alt="" width={48} height={48} />
      {post.body.map((p, i) => <p key={i}>{p}</p>)}
    </main>
  );
}
