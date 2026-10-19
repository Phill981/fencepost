import Link from "next/link";
import { notFound } from "next/navigation";
import { DOCS, findDoc } from "@/lib/content";

export default async function Doc({ params }: { params: Promise<{ slug?: string[] }> }) {
  const { slug = [] } = await params;
  const doc = findDoc(slug);
  if (!doc) notFound();
  return (
    <main className="page post">
      <h1>{doc.title}</h1>
      {doc.body.map((p, i) => <p key={i}>{p}</p>)}
      <h2>Pages</h2>
      <ul>
        {DOCS.map((d) => <li key={d.slug}><Link href={`/docs/${d.slug}`}>{d.title}</Link> <code>/docs/{d.slug}</code></li>)}
      </ul>
    </main>
  );
}
