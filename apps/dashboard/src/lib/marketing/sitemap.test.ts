import { describe, expect, it } from 'vitest';
import { FAMILIES } from './bots-data';
import { SHOW_AGENCIES } from './site';
import { sitemapPaths, sitemapXml } from './sitemap';

describe('sitemap', () => {
	it('lists every directory page, guide and the new marketing pages once', () => {
		const paths = sitemapPaths();
		expect(new Set(paths).size).toBe(paths.length);
		expect(paths.filter((p) => p.startsWith('/bots/'))).toHaveLength(FAMILIES.length);
		for (const p of ['/radar', '/gdpr', '/resources', '/crawlers', '/bots/gptbot']) {
			expect(paths).toContain(p);
		}
		// The agency page is listed only while it is public.
		expect(paths.includes('/agencies')).toBe(SHOW_AGENCIES);
		// Product screens never go into the sitemap.
		expect(paths).not.toContain('/overview');
	});

	it('renders absolute, escaped URLs', () => {
		const xml = sitemapXml(['/a?b=1&c=2']);
		expect(xml).toContain('<loc>https://fencepost.dev/a?b=1&amp;c=2</loc>');
		expect(xml.startsWith('<?xml')).toBe(true);
	});
});
