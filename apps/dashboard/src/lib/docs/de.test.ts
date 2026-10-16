import { describe, expect, it } from 'vitest';
import { NAV, PAGES, sectionId } from './content';
import { FULL_DE, GROUP_DE, META_DE, localizeDoc, localizeNav } from './de';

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

	it('pages without a German body are marked English only', () => {
		const detection = PAGES.find((p) => p.slug === 'detection')!;
		expect(localizeDoc(detection, 'de').englishOnly).toBe(true);
		expect(localizeDoc(detection, 'en').englishOnly).toBe(false);
		const start = PAGES.find((p) => p.slug === 'getting-started')!;
		expect(localizeDoc(start, 'de').englishOnly).toBe(false);
	});

	it('the German nav keeps every slug', () => {
		const de = localizeNav(NAV, 'de');
		expect(de.flatMap((g) => g.items.map((i) => i.slug))).toEqual(
			NAV.flatMap((g) => g.items.map((i) => i.slug))
		);
		expect(de[0].label).toBe('Erste Schritte');
	});
});
