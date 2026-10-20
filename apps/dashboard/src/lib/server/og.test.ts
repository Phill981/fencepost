import { describe, expect, it } from 'vitest';
import { ogCard } from '$lib/marketing/og';
import { clip, renderOgPng } from './og';

describe('renderOgPng', () => {
	it('renders a 1200×630 PNG', async () => {
		const png = await renderOgPng(ogCard('bots-claudebot', 'de')!);
		const view = new DataView(png.buffer, png.byteOffset, png.byteLength);
		expect([...png.slice(1, 4)].map((c) => String.fromCharCode(c)).join('')).toBe('PNG');
		expect(view.getUint32(16)).toBe(1200);
		expect(view.getUint32(20)).toBe(630);
	}, 20_000);

	it('clips long text at a word', () => {
		expect(clip('short', 10)).toBe('short');
		expect(clip('one two three four five', 14)).toBe('one two three…');
	});
});
