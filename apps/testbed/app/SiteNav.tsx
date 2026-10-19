import Link from "next/link";

export function SiteNav() {
  return (
    <nav className="site-nav">
      <Link href="/" className="brand">Fencepost testbed</Link>
      <Link href="/blog">Blog</Link>
      <Link href="/docs">Docs</Link>
      <Link href="/pricing">Pricing</Link>
      <Link href="/catalog">Catalog</Link>
      <a href="/rss.xml">RSS</a>
      <a href="/robots.txt">robots.txt</a>
      <a href="/llms.txt">llms.txt</a>
      <span className="spacer" />
      <Link href="/troubleshoot">Troubleshoot</Link>
      <Link href="/">Console</Link>
    </nav>
  );
}
