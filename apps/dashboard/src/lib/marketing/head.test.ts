import { describe, expect, it } from 'vitest';
import { headLinks, hreflangs } from './head';

describe('headLinks', () => {
	it('gives each language its own canonical and both alternates', () => {
		const de = headLinks('/bots/gptbot', 'de');
		expect(de.canonical).toBe('https://fencepost.dev/de/bots/gptbot');
		expect(de.alternates).toEqual([
			{ hreflang: 'en', href: 'https://fencepost.dev/bots/gptbot' },
			{ hreflang: 'de', href: 'https://fencepost.dev/de/bots/gptbot' },
			{ hreflang: 'x-default', href: 'https://fencepost.dev/bots/gptbot' }
		]);
		expect(de.ogLocale).toBe('de_AT');
		expect(de.ogLocaleAlternate).toBe('en_GB');
		expect(de.image).toBe('https://fencepost.dev/og/de/bots-gptbot.png');

		const en = headLinks('/', 'en');
		expect(en.canonical).toBe('https://fencepost.dev/');
		expect(en.image).toBe('https://fencepost.dev/og/en/home.png');
		expect(hreflangs('/')[1].href).toBe('https://fencepost.dev/de');
	});
});
