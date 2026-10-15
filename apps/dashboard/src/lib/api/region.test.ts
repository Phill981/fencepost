import { afterEach, describe, expect, it, vi } from 'vitest';

const envMock = vi.hoisted(() => ({ PUBLIC_CONTROL_URL: '' as string | undefined }));
vi.mock('$env/dynamic/public', () => ({ env: envMock }));

import {
	changeSummary,
	explanation,
	fetchSiteRegion,
	resetDemo,
	saveSiteRegion,
	type SiteRegion
} from './region';
import { selectSite } from './site';

const json = (body: unknown, status = 200) =>
	new Response(JSON.stringify(body), {
		status,
		headers: { 'content-type': 'application/json' }
	});

function stubFetch(impl: (url: string, init?: RequestInit) => Response) {
	const fn = vi.fn(async (url: string | URL | Request, init?: RequestInit) =>
		impl(String(url), init)
	);
	vi.stubGlobal('fetch', fn);
	return fn;
}

const VIEW: SiteRegion = {
	siteId: 'site_1',
	siteName: 'Shop',
	region: 'eu',
	editable: true,
	lockedReason: null,
	orgDefault: 'eu',
	regions: [
		{ id: 'eu', label: 'EU', location: 'Germany / Finland', available: true },
		{ id: 'us', label: 'US', location: 'United States', available: true }
	]
};

afterEach(() => {
	selectSite(null);
	resetDemo();
	envMock.PUBLIC_CONTROL_URL = '';
	vi.unstubAllGlobals();
});

describe('copy', () => {
	it('explains an editable and a fixed region in plain words', () => {
		expect(explanation(VIEW)).toContain('stored and read only in EU (Germany / Finland)');
		expect(explanation(VIEW)).toContain('until the site key is first used');
		const fixed = explanation({ ...VIEW, editable: false, region: 'us' });
		expect(fixed).toBe('Events of Shop are stored and read only in US (United States).');
	});

	it('summarises a change before it is saved', () => {
		expect(changeSummary(VIEW, 'us')).toContain('in US (United States) instead of EU');
	});
});

describe('demo (no control plane)', () => {
	it('serves a flagged demo view and remembers a change', async () => {
		const view = await fetchSiteRegion();
		expect(view?.demo).toBe(true);
		expect((await saveSiteRegion('us')).region).toBe('us');
		expect((await fetchSiteRegion())?.region).toBe('us');
	});
});

describe('control plane', () => {
	it('loads the selected site and saves with PUT', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control';
		selectSite('site_1');
		const fn = stubFetch((url, init) => {
			if (init?.method === 'PUT') return json({ ...VIEW, region: 'us' });
			return json(VIEW);
		});
		expect((await fetchSiteRegion())?.siteId).toBe('site_1');
		expect(fn.mock.calls[0][0]).toBe('http://control/api/v1/site/region?site=site_1');
		const saved = await saveSiteRegion('us');
		expect(saved.region).toBe('us');
		expect(JSON.parse(String(fn.mock.calls[1][1]?.body))).toEqual({ region: 'us' });
	});

	it('is honest on failure: null on load, the server reason on save', async () => {
		envMock.PUBLIC_CONTROL_URL = 'http://control';
		stubFetch(() => json({ detail: 'The data region is fixed: …' }, 409));
		expect(await fetchSiteRegion()).toBeNull();
		await expect(saveSiteRegion('us')).rejects.toThrow('The data region is fixed');
	});
});
