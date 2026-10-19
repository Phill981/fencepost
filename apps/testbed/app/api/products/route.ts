import { NextResponse } from "next/server";
import { PRODUCTS, findProduct } from "@/lib/content";

/** The site's own JSON API: an /api/* route the policy can match; never challenged. */
export function GET(request: Request) {
  const id = new URL(request.url).searchParams.get("id");
  if (id) {
    const product = findProduct(Number(id));
    return product ? NextResponse.json(product) : NextResponse.json({ error: "not found" }, { status: 404 });
  }
  return NextResponse.json({ items: PRODUCTS.slice(0, 10), total: PRODUCTS.length });
}
