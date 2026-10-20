import { describe, expect, it } from 'vitest';
import { PAGES, getPage, sectionId } from '$lib/docs/content';
import { GUIDES, guideBySlug } from './guides';

const LINK = /\[[^\]]+\]\(([^)]+)\)/g;

describe('guides', () => {
	it('have unique url-safe slugs and both languages with the same anchors', () => {
		expect(new Set(GUIDES.map((g) => g.slug)).size).toBe(GUIDES.length);
		for (const g of GUIDES) {
			expect(g.slug).toMatch(/^[a-z0-9-]+$/);
			expect(guideBySlug(g.slug)).toBe(g);
			const en = g.body.en.sections.map(sectionId);
			const de = g.body.de.sections.map(sectionId);
			expect(de).toEqual(en);
			expect(new Set(en).size).toBe(en.length);
			expect(g.body.de.title).not.toBe(g.body.en.title);
		}
	});

	it('make no traffic or customer claims they cannot back', () => {
		const text = JSON.stringify(GUIDES);
		expect(text).not.toMatch(/we (analy[sz]ed|measured|saw)/i);
		expect(text).not.toMatch(/\d+(\.\d+)?\s?(M|million|k)\s+requests/i);
		expect(text).not.toMatch(/\d+\s?% of (all )?(traffic|requests|sites)/i);
	});

	it('only link to pages and anchors that exist', () => {
		const internal = new Set(['/radar', '/agencies', '/crawlers', '/gdpr', '/resources']);
		for (const g of GUIDES) {
			for (const body of [g.body.en, g.body.de]) {
				const links = [...JSON.stringify(body).matchAll(LINK)].map((m) => m[1]);
				for (const href of links) {
					if (href.startsWith('/docs/')) {
						const [slug, anchor] = href.slice(6).split('#');
						const page = getPage(slug);
						expect(page, href).toBeDefined();
						if (anchor) expect(page!.sections.map(sectionId), href).toContain(anchor);
					} else {
						expect(internal.has(href), href).toBe(true);
					}
				}
			}
		}
		expect(PAGES.length).toBeGreaterThan(0);
	});
});
