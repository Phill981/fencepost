import Link from "next/link";
import { catalogPage } from "@/lib/content";

export default async function Catalog({ searchParams }: { searchParams: Promise<{ page?: string }> }) {
  const { page } = await searchParams;
  const data = catalogPage(Number(page ?? "1"));
  return (
    <main className="page post">
      <h1>Catalog · page {data.page} of {data.pages}</h1>
      <p className="lead">Paginated listing (<code>?page=n</code>) for the burst and crawl buttons. The SDK reports the path without the query.</p>
      <div className="products">
        {data.items.map((p) => (
          <div className="product" key={p.id}>
            <Link href={`/products/${p.id}`}>{p.name}</Link>
            <div className="price">€{p.price.toFixed(2)}</div>
          </div>
        ))}
      </div>
      <p className="pager">
        {data.page > 1 && <Link href={`/catalog?page=${data.page - 1}`}>← previous</Link>}
        {data.page < data.pages && <Link href={`/catalog?page=${data.page + 1}`}>next →</Link>}
      </p>
    </main>
  );
}
