import { describe, expect, it } from 'vitest';
import { catalogue, NAMESPACES } from './catalogue';
import { detectLocale } from './locale.svelte';
import { translate } from './translate';
import type { Msg } from './types';

function placeholders(msg: Msg): string[] {
	const texts = typeof msg === 'string' ? [msg] : Object.values(msg);
	const names = new Set<string>();
	for (const s of texts) for (const m of s.matchAll(/\{(\w+)\}/g)) names.add(m[1]);
	return [...names].sort();
}

describe('message catalogue', () => {
	for (const [name, ns] of Object.entries(NAMESPACES)) {
		const en = ns.en as Record<string, Msg>;
		const de = ns.de as Record<string, Msg>;

		it(`${name}: every English key has a German text and vice versa`, () => {
			const missingDe = Object.keys(en).filter((k) => !(k in de));
			const missingEn = Object.keys(de).filter((k) => !(k in en));
			expect(missingDe, 'keys missing in de').toEqual([]);
			expect(missingEn, 'keys missing in en').toEqual([]);
		});

		it(`${name}: no empty texts, same placeholders and plural shape`, () => {
			for (const k of Object.keys(en)) {
				const a = en[k];
				const b = de[k];
				if (b === undefined) continue;
				expect(typeof a, k).toBe(typeof b);
				for (const s of typeof b === 'string' ? [b] : Object.values(b)) {
					expect(s.trim().length, `${k} is empty in de`).toBeGreaterThan(0);
				}
				expect(placeholders(b), k).toEqual(placeholders(a));
			}
		});
	}

	it('no key is defined by two namespaces', () => {
		const seen = new Map<string, string>();
		const dupes: string[] = [];
		for (const [name, ns] of Object.entries(NAMESPACES)) {
			for (const k of Object.keys(ns.en)) {
				if (seen.has(k)) dupes.push(`${k} (${seen.get(k)} + ${name})`);
				seen.set(k, name);
			}
		}
		expect(dupes).toEqual([]);
	});

	it('the merged catalogues have the same size', () => {
		expect(Object.keys(catalogue.de).length).toBe(Object.keys(catalogue.en).length);
	});
});

describe('translate', () => {
	it('interpolates and formats numbers per locale', () => {
		expect(translate('en', 'common.requests', { count: 12345 })).toBe('12,345 requests');
		expect(translate('de', 'common.requests', { count: 12345 })).toBe('12.345 Anfragen');
	});

	it('picks the plural form', () => {
		expect(translate('en', 'common.requests', { count: 1 })).toBe('1 request');
		expect(translate('de', 'common.requests', { count: 1 })).toBe('1 Anfrage');
		expect(translate('de', 'common.requests', { count: 0 })).toBe('0 Anfragen');
	});
});

describe('detectLocale', () => {
	it('prefers the stored choice', () => {
		expect(detectLocale('en', ['de-AT'])).toBe('en');
		expect(detectLocale('de', ['en-US'])).toBe('de');
	});
	it('falls back to the first supported browser language', () => {
		expect(detectLocale(null, ['fr-FR', 'de-CH', 'en'])).toBe('de');
		expect(detectLocale('garbage', ['en-GB'])).toBe('en');
	});
	it('defaults to English', () => {
		expect(detectLocale(null, [])).toBe('en');
		expect(detectLocale(null, ['fr', 'it'])).toBe('en');
	});
});

describe('localized marketing data', () => {
	it('pricing has the same shape in every language', async () => {
		const { PRICING, tiersFor, comparisonFor } = await import('$lib/marketing/pricing');
		const en = tiersFor('en');
		const de = tiersFor('de');
		expect(de.map((t) => t.name)).toEqual(en.map((t) => t.name));
		expect(de.map((t) => t.id)).toEqual(en.map((t) => t.id));
		expect(en.map((t) => t.id)).toEqual(['free', 'starter', 'growth', 'agency']);
		expect(de.map((t) => t.features.length)).toEqual(en.map((t) => t.features.length));
		for (const tier of [...en, ...de]) {
			expect(tier.cta).not.toBe('');
			expect(tier.ctaSignedIn).not.toBe('');
		}
		expect(comparisonFor('de').length).toBe(comparisonFor('en').length);
		expect(PRICING.de.faq.map((f) => f.id)).toEqual(PRICING.en.faq.map((f) => f.id));
	});
});
