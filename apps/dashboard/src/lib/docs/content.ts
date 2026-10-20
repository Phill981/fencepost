/** The docs site: page registry, sidebar navigation and prev/next ordering. */
import { slugify } from './inline';
import { alertWebhooks } from './pages/alert-webhooks';
import { cli } from './pages/cli';
import { cloudflareWorker } from './pages/cloudflare-worker';
import { connectivity } from './pages/connectivity';
import { detection } from './pages/detection';
import { fastapi } from './pages/fastapi';
import { gettingStarted } from './pages/getting-started';
import { go } from './pages/go';
import { managementApi } from './pages/management-api';
import { mcp } from './pages/mcp';
import { nextjs } from './pages/nextjs';
import { policies } from './pages/policies';
import { php } from './pages/php';
import { privacy } from './pages/privacy';
import { ruby } from './pages/ruby';
import { trust } from './pages/trust';
import type { DocPage, DocSection } from './types';

/** All pages, in reading order (this order drives prev/next). */
export const PAGES: DocPage[] = [
	gettingStarted,
	nextjs,
	fastapi,
	go,
	ruby,
	php,
	cloudflareWorker,
	detection,
	policies,
	privacy,
	trust,
	connectivity,
	managementApi,
	alertWebhooks,
	mcp,
	cli
];

export interface NavGroup {
	label: string;
	items: { slug: string; title: string }[];
}

/** Sidebar navigation: pages grouped by `group`, groups in first-seen order. */
export function buildNav(pages: DocPage[] = PAGES): NavGroup[] {
	const groups: NavGroup[] = [];
	for (const p of pages) {
		let g = groups.find((x) => x.label === p.group);
		if (!g) groups.push((g = { label: p.group, items: [] }));
		g.items.push({ slug: p.slug, title: p.title });
	}
	return groups;
}

export const NAV: NavGroup[] = buildNav();

export function getPage(slug: string, pages: DocPage[] = PAGES): DocPage | undefined {
	return pages.find((p) => p.slug === slug);
}

export interface PageLink {
	slug: string;
	title: string;
}

/** Previous and next page in reading order, or null at either end. */
export function prevNext(
	slug: string,
	pages: DocPage[] = PAGES
): { prev: PageLink | null; next: PageLink | null } {
	const i = pages.findIndex((p) => p.slug === slug);
	if (i === -1) return { prev: null, next: null };
	const link = (p: DocPage | undefined) => (p ? { slug: p.slug, title: p.title } : null);
	return { prev: link(pages[i - 1]), next: link(pages[i + 1]) };
}

export function sectionId(s: DocSection): string {
	return s.id ?? slugify(s.heading);
}
