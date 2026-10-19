/** The site's own content: a few posts, docs pages and products. */
export interface Post {
  slug: string;
  title: string;
  date: string;
  excerpt: string;
  body: string[];
}

export const POSTS: Post[] = [
  {
    slug: "hello-world",
    title: "Hello, world: what this site is for",
    date: "2026-10-01",
    excerpt: "A page that exists to be crawled, so you can watch what happens when it is.",
    body: [
      "This blog is the enforced route of the default Fencepost policy: in the seeded Demo Site, `/blog/*` blocks verified AI-training crawlers while everything else only records. Every request to this page passes through the middleware, and the console at the site root shows the decision it got.",
      "Nothing here is real content. The point is that a crawler, a browser and a script all request the same URL and get different answers.",
    ],
  },
  {
    slug: "second-post",
    title: "Second post: assets and the asset ratio",
    date: "2026-10-05",
    excerpt: "Browsers fetch stylesheets and images; most crawlers do not. The detection notices.",
    body: [
      "A real browser that opens this page also fetches `/assets/site.css`, `/assets/logo.svg` and `/assets/app.js`. A crawler that only ever requests HTML trips the asset-starvation heuristic after ten or so pages.",
      "The \"asset-starved crawl\" button on the console reproduces exactly that: a dozen HTML pages from one address, no assets.",
    ],
  },
  {
    slug: "third-post",
    title: "Third post: monitor first, then enforce",
    date: "2026-10-12",
    excerpt: "In monitor mode the verdict is recorded and the request passes; flip the route and the same request gets a 403.",
    body: [
      "Open the dashboard, switch the `/blog/*` route rule to enforce and compile. Within about a minute the decision API serves `mode: enforce` for this path, and the GPTBot button on the console turns from a 200 into a 403.",
      "Switch it back and the 403 goes away again. Nothing on this server needs a restart.",
    ],
  },
];

export function findPost(slug: string): Post | undefined {
  return POSTS.find((p) => p.slug === slug);
}

export interface DocPage {
  slug: string;
  title: string;
  body: string[];
}

export const DOCS: DocPage[] = [
  {
    slug: "",
    title: "Documentation",
    body: ["A second content tree, so route rules like `/docs/*` have something to match."],
  },
  {
    slug: "quickstart",
    title: "Quickstart",
    body: ["Install the middleware, set the key, deploy in monitor mode. The same steps the real docs describe."],
  },
  {
    slug: "api",
    title: "API reference",
    body: ["`/api/products` on this site is a JSON route; the middleware sees it like any other request, but a challenge is never served on it."],
  },
  {
    slug: "api/errors",
    title: "API errors",
    body: ["A nested docs page, two segments deep, for `/docs/:rest+` style patterns."],
  },
];

export function findDoc(slug: string[]): DocPage | undefined {
  const key = slug.join("/");
  return DOCS.find((d) => d.slug === key);
}

export interface Product {
  id: number;
  name: string;
  price: number;
  blurb: string;
}

export const PRODUCTS: Product[] = Array.from({ length: 48 }, (_, i) => ({
  id: i + 1,
  name: `Fence post no. ${i + 1}`,
  price: 12 + (i % 7) * 3.5,
  blurb: `A ${["pressure-treated", "cedar", "steel", "composite"][i % 4]} post, ${1.8 + (i % 3) * 0.3} m, for the catalog pages the crawl buttons walk through.`,
}));

export const CATALOG_PAGE_SIZE = 8;

export function catalogPage(page: number): { page: number; pages: number; items: Product[] } {
  const pages = Math.ceil(PRODUCTS.length / CATALOG_PAGE_SIZE);
  const p = Math.min(Math.max(1, Math.floor(page) || 1), pages);
  return { page: p, pages, items: PRODUCTS.slice((p - 1) * CATALOG_PAGE_SIZE, p * CATALOG_PAGE_SIZE) };
}

export function findProduct(id: number): Product | undefined {
  return PRODUCTS.find((p) => p.id === id);
}
