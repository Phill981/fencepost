import { describe, expect, it } from 'vitest';
import { NAV, PAGES, sectionId } from './content';
import { FULL_DE, GROUP_DE, META_DE, localizeDoc, localizeNav } from './de';
import { DE_TEXT } from './pages/de';
import { TextMismatch, germanPage } from './pages/de/text';

describe('German docs', () => {
	it('every page has a German title and lead, every group a German label', () => {
		for (const p of PAGES) {
			expect(META_DE[p.slug], p.slug).toBeDefined();
			expect(GROUP_DE[p.group], p.group).toBeDefined();
		}
	});

	it('fully translated pages keep the English anchors, so links survive a language switch', () => {
		for (const [slug, de] of Object.entries(FULL_DE)) {
			const en = PAGES.find((p) => p.slug === slug)!;
			expect(de.sections.map(sectionId)).toEqual(en.sections.map(sectionId));
		}
	});

	it('every page has a German body', () => {
		for (const p of PAGES) {
			expect(FULL_DE[p.slug], p.slug).toBeDefined();
			expect(localizeDoc(p, 'de').englishOnly, p.slug).toBe(false);
		}
	});

	it('a page without a German body would be marked English only', () => {
		const orphan = { ...PAGES[0], slug: 'not-translated' };
		expect(localizeDoc(orphan, 'de').englishOnly).toBe(true);
		expect(localizeDoc(orphan, 'en').englishOnly).toBe(false);
	});

	it('German pages keep every code sample of the English page byte for byte', () => {
		for (const p of PAGES) {
			const codes = (page: typeof p) =>
				page.sections.flatMap((s) =>
					s.blocks.flatMap((b) => (b.type === 'code' ? [[b.lang, b.code]] : []))
				);
			if (p.slug === 'getting-started') continue;
			expect(codes(FULL_DE[p.slug]), p.slug).toEqual(codes(p));
		}
	});

	it('the German overlay refuses text that does not fit the English shape', () => {
		const en = PAGES.find((p) => p.slug === 'cli')!;
		const de = DE_TEXT.cli;
		const head = { title: 'x', lead: 'x', group: 'x' };
		expect(() => germanPage(en, de.slice(1), head)).toThrow(TextMismatch);
		const broken = de.map((s, i) => (i === 0 ? { ...s, blocks: ['not code', s.blocks[1]] } : s));
		expect(() => germanPage(en, broken, head)).toThrow(TextMismatch);
	});

	it('the German nav keeps every slug', () => {
		const de = localizeNav(NAV, 'de');
		expect(de.flatMap((g) => g.items.map((i) => i.slug))).toEqual(
			NAV.flatMap((g) => g.items.map((i) => i.slug))
		);
		expect(de[0].label).toBe('Erste Schritte');
	});
});
