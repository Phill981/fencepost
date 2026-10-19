import Link from "next/link";

// No prefetching: prefetched pages would show up in the decisions table.

export function SiteNav() {
  return (
    <nav className="site-nav">
      <Link href="/" prefetch={false} className="brand">Fencepost testbed</Link>
      <Link href="/blog" prefetch={false}>Blog</Link>
      <Link href="/docs" prefetch={false}>Docs</Link>
      <Link href="/pricing" prefetch={false}>Pricing</Link>
      <Link href="/catalog" prefetch={false}>Catalog</Link>
      <a href="/rss.xml">RSS</a>
      <a href="/robots.txt">robots.txt</a>
      <a href="/llms.txt">llms.txt</a>
      <span className="spacer" />
      <Link href="/troubleshoot" prefetch={false}>Troubleshoot</Link>
      <Link href="/" prefetch={false}>Console</Link>
    </nav>
  );
}
