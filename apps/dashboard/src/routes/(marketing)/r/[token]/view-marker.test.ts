import { describe, expect, it } from 'vitest';
import { viewMarkerStripped } from './view-marker';

describe('viewMarkerStripped', () => {
	it('drops ?view=1 so the address bar shows the stable share URL', () => {
		const out = viewMarkerStripped(new URL('http://localhost:8080/r/abc?view=1'));
		expect(out?.href).toBe('http://localhost:8080/r/abc');
	});

	it('keeps other query params and the hash', () => {
		const out = viewMarkerStripped(new URL('http://x.test/r/abc?utm_source=slack&view=1#top'));
		expect(out?.href).toBe('http://x.test/r/abc?utm_source=slack#top');
	});

	it('returns null when there is no marker (nothing to replace)', () => {
		expect(viewMarkerStripped(new URL('http://x.test/r/abc'))).toBeNull();
	});
});
