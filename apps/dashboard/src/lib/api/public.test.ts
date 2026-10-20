import { describe, expect, it } from 'vitest';
import {
	domainFromQuery,
	fetchRadar,
	highlights,
	radarErrorCode,
	sendInquiry,
	type RadarResult
} from './public';

const json = (status: number, body: unknown) =>
	(async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

describe('public API client', () => {
	it('maps refusals onto UI error codes', () => {
		expect(radarErrorCode(429, null)).toBe('rate');
		expect(radarErrorCode(503, null)).toBe('unavailable');
		expect(radarErrorCode(400, { detail: { code: 'not_public' } })).toBe('not_public');
		expect(radarErrorCode(422, { detail: { code: 'unresolvable' } })).toBe('unresolvable');
		expect(radarErrorCode(500, { detail: 'boom' })).toBe('generic');
	});

	it('never invents a result without a control plane or on network failure', async () => {
		expect(await fetchRadar('example.com', fetch, '')).toEqual({ ok: false, code: 'unavailable' });
		const failing = (async () => {
			throw new TypeError('offline');
		}) as unknown as typeof fetch;
		expect(await fetchRadar('example.com', failing, 'http://c')).toEqual({
			ok: false,
			code: 'unavailable'
		});
	});

	it('returns the scan and passes the domain encoded', async () => {
		let url = '';
		const ok = (async (u: string) => {
			url = u;
			return new Response(JSON.stringify({ domain: 'example.com' }), { status: 200 });
		}) as unknown as typeof fetch;
		const r = await fetchRadar('exa mple.com', ok, 'http://c/');
		expect(url).toBe('http://c/public/radar?domain=exa%20mple.com');
		expect(r.ok && r.value.domain).toBe('example.com');
		expect(await fetchRadar('x', json(400, { detail: { code: 'invalid' } }), 'http://c')).toEqual({
			ok: false,
			code: 'invalid'
		});
	});

	it('sends an inquiry and reports refusals', async () => {
		const body = { email: 'a@b.co', company: '', sites: null, message: '', website: '' };
		expect(await sendInquiry(body, json(202, { ok: true }), 'http://c')).toEqual({
			ok: true,
			value: true
		});
		expect(await sendInquiry(body, json(429, {}), 'http://c')).toEqual({ ok: false, code: 'rate' });
		expect(await sendInquiry(body, json(403, {}), 'http://c')).toEqual({
			ok: false,
			code: 'generic',
			reason: 'HTTP 403'
		});
		expect(await sendInquiry(body, fetch, '')).toEqual({ ok: false, code: 'unavailable' });
	});

	it('reads the shared domain and picks mentioned highlights in order', () => {
		expect(domainFromQuery('?d=%20example.com%20')).toBe('example.com');
		expect(domainFromQuery('')).toBe('');
		const fam = (slug: string, mentioned: boolean) => ({ slug, mentioned }) as never;
		const r = {
			families: [fam('ccbot', true), fam('gptbot', true), fam('claudebot', false)]
		} as unknown as RadarResult;
		expect(highlights(r).map((f) => f.slug)).toEqual(['gptbot', 'ccbot']);
	});
});
