import { describe, expect, it } from 'vitest';
import { FAMILIES } from './bots-data';
import { SHOW_AGENCIES } from './site';
import { sitemapPaths, sitemapUrls, sitemapXml } from './sitemap';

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

	it('lists every localized page in both languages with hreflang alternates', () => {
		const urls = sitemapUrls();
		expect(new Set(urls).size).toBe(urls.length);
		for (const p of ['/', '/de', '/pricing', '/de/pricing', '/de/bots/gptbot', '/de/docs']) {
			expect(urls).toContain(p);
		}
		// one URL only for pages without a German twin
		expect(urls).toContain('/status');
		expect(urls).not.toContain('/de/status');
		expect(urls).not.toContain('/de/legal/terms');
		expect(urls.includes('/de/agencies')).toBe(SHOW_AGENCIES);

		const xml = sitemapXml(['/pricing', '/status']);
		expect(xml).toContain('xmlns:xhtml="http://www.w3.org/1999/xhtml"');
		expect(xml).toContain('<loc>https://fencepost.dev/de/pricing</loc>');
		expect(xml.match(/hreflang="de" href="https:\/\/fencepost.dev\/de\/pricing"/g)).toHaveLength(2);
		expect(xml.match(/hreflang="x-default" href="https:\/\/fencepost.dev\/pricing"/g)).toHaveLength(
			2
		);
		const status = xml.slice(xml.indexOf('/status</loc>'));
		expect(status.slice(0, status.indexOf('</url>'))).not.toContain('xhtml:link');
	});
});
