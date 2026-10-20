import { describe, expect, it } from 'vitest';
import { GUIDES } from '$lib/resources/guides';
import { FAMILIES } from './bots-data';
import { ogCard, ogEntries, ogImagePath, ogKey, ogKeys } from './og';
import { SHOW_AGENCIES } from './site';

describe('OG cards', () => {
	it('has one card per directory page, guide and index page, in both languages', () => {
		const keys = ogKeys();
		expect(new Set(keys).size).toBe(keys.length);
		expect(keys.filter((k) => k.startsWith('bots-'))).toHaveLength(FAMILIES.length);
		expect(keys.filter((k) => k.startsWith('guide-'))).toHaveLength(GUIDES.length);
		for (const k of ['home', 'pricing', 'crawlers', 'resources', 'docs', 'radar', 'gdpr']) {
			expect(keys).toContain(k);
		}
		expect(keys.includes('agencies')).toBe(SHOW_AGENCIES);
		expect(ogEntries()).toHaveLength(keys.length * 2);
		for (const { key, lang } of ogEntries())
			expect([key, ogCard(key, lang)]).not.toEqual([key, null]);
	});

	it('maps pages to cards', () => {
		expect(ogKey('/')).toBe('home');
		expect(ogKey('/bots/gptbot')).toBe('bots-gptbot');
		expect(ogKey('/resources/bot-free-analytics')).toBe('guide-bot-free-analytics');
		expect(ogKey('/docs/nextjs')).toBe('docs');
		expect(ogKey('/bots/no-such-bot')).toBe('home');
		expect(ogImagePath('/pricing', 'de')).toBe('/og/de/pricing.png');
		expect(ogCard('nope', 'en')).toBeNull();
	});

	it('writes the card in the page language', () => {
		const de = ogCard('bots-gptbot', 'de')!;
		expect(de.title).toBe('GPTBot');
		expect(de.eyebrow).toContain('Bot-Verzeichnis');
		expect(de.url).toBe('fencepost.dev/de/bots/gptbot');
		expect(de.pill).toBe('Standard: Blockieren');
		const en = ogCard('pricing', 'en')!;
		expect(en.url).toBe('fencepost.dev/pricing');
		expect(ogCard('home', 'de')!.url).toBe('fencepost.dev/de');
	});
});
