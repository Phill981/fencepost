import { describe, expect, it } from 'vitest';
import { DEFAULT_NEXT, loginHref, safeNext } from './next';

describe('safeNext', () => {
	it.each([
		null,
		undefined,
		'',
		'overview',
		'https://evil.example/',
		'http:/evil.example',
		'//evil.example/x',
		'/\\evil.example',
		'/\\/evil.example',
		'\\\\evil.example',
		'/\t/evil.example',
		'/\n/evil.example',
		'/ /evil.example',
		'javascript:alert(1)',
		'/login',
		'/login/',
		'/login/verify?token=x',
		'/signup?next=/x',
		'/' + 'a'.repeat(2001)
	])('rejects %j', (raw) => {
		expect(safeNext(raw)).toBe(DEFAULT_NEXT);
	});

	it.each(['/overview', '/traffic?range=7d&site=site_1', '/bots#gptbot', '/onboarding', '/loginx'])(
		'keeps %s',
		(raw) => {
			expect(safeNext(raw)).toBe(raw);
		}
	);

	it('agrees with the URL parser: a kept path never leaves the origin', () => {
		const base = 'https://app.fencepost.test';
		for (const raw of ['/traffic?x=1', '/%2F%2Fevil.example', '/a/../b', '/@evil.example']) {
			expect(new URL(safeNext(raw), base).origin).toBe(base);
		}
	});
});

describe('loginHref', () => {
	it('carries the page as next', () => {
		expect(loginHref('/traffic?range=7d')).toBe('/login?next=%2Ftraffic%3Frange%3D7d');
	});
	it('drops a default or unsafe next', () => {
		expect(loginHref('/overview')).toBe('/login');
		expect(loginHref('//evil.example')).toBe('/login');
	});
});
