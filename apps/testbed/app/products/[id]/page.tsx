import Link from "next/link";
import { notFound } from "next/navigation";
import { findProduct } from "@/lib/content";

export default async function ProductPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const product = findProduct(Number(id));
  if (!product) notFound();
  return (
    <main className="page post">
      <p><Link href="/catalog">← Catalog</Link></p>
      <h1>{product.name}</h1>
      <p className="price">€{product.price.toFixed(2)}</p>
      <p>{product.blurb}</p>
      <p className="note">JSON: <a href={`/api/products?id=${product.id}`}>/api/products?id={product.id}</a></p>
    </main>
  );
}
