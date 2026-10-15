import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('$env/dynamic/public', () => ({ env: { PUBLIC_CONTROL_URL: 'http://cp.test/' } }));

import { ui } from '../ui.svelte';
import { api } from './index';
import {
	reloadSelectedSite,
	selectedSite,
	selectSite,
	SITE_STORAGE_KEY,
	switchSite,
	withSite
} from './site';

function memoryStorage(): Storage {
	const data = new Map<string, string>();
	return {
		get length() {
			return data.size;
		},
		clear: () => data.clear(),
		getItem: (k) => data.get(k) ?? null,
		key: (i) => [...data.keys()][i] ?? null,
		removeItem: (k) => void data.delete(k),
		setItem: (k, v) => void data.set(k, String(v))
	};
}

beforeEach(() => {
	vi.stubGlobal('localStorage', memoryStorage());
	selectSite(null);
});

afterEach(() => {
	vi.unstubAllGlobals();
});

describe('withSite', () => {
	it('appends ?site= or &site= and encodes the id', () => {
		expect(withSite('/policy', 'site_a')).toBe('/policy?site=site_a');
		expect(withSite('/stats/overview?range=24h', 'site_a')).toBe(
			'/stats/overview?range=24h&site=site_a'
		);
		expect(withSite('/policy', 'a b&c')).toBe('/policy?site=a%20b%26c');
	});

	it('leaves the path alone when no site is selected', () => {
		expect(withSite('/policy')).toBe('/policy');
		expect(withSite('/policy', null)).toBe('/policy');
	});
});

describe('site store', () => {
	it('persists the selection in localStorage and reads it back', () => {
		selectSite('site_b');
		expect(selectedSite()).toBe('site_b');
		expect(localStorage.getItem(SITE_STORAGE_KEY)).toBe('site_b');
		localStorage.setItem(SITE_STORAGE_KEY, 'site_c');
		expect(reloadSelectedSite()).toBe('site_c');
		selectSite(null);
		expect(localStorage.getItem(SITE_STORAGE_KEY)).toBeNull();
	});

	it('survives storage that throws', () => {
		vi.stubGlobal('localStorage', {
			getItem: () => {
				throw new Error('blocked');
			},
			setItem: () => {
				throw new Error('blocked');
			},
			removeItem: () => {
				throw new Error('blocked');
			}
		});
		expect(() => selectSite('site_x')).not.toThrow();
		expect(selectedSite()).toBe('site_x');
		expect(reloadSelectedSite()).toBeNull();
	});

	it('switchSite updates the store before the reactive ui state', () => {
		switchSite('site_z');
		expect(selectedSite()).toBe('site_z');
		expect(ui.siteId).toBe('site_z');
	});
});

describe('api query param injection', () => {
	it('get and send carry the selected site', async () => {
		const urls: string[] = [];
		vi.stubGlobal(
			'fetch',
			vi.fn(async (url: string) => {
				urls.push(url);
				return new Response('{"version":3}', { status: 200 });
			})
		);
		selectSite('site_q');
		await api.overviewStats('7d');
		await api.policy();
		await api.savePolicy({ version: 2 } as never);
		expect(urls).toEqual([
			'http://cp.test/api/v1/stats/overview?range=7d&site=site_q',
			'http://cp.test/api/v1/policy?site=site_q',
			'http://cp.test/api/v1/policy?site=site_q'
		]);
	});

	it('omits the param when nothing is selected', async () => {
		const urls: string[] = [];
		vi.stubGlobal(
			'fetch',
			vi.fn(async (url: string) => {
				urls.push(url);
				return new Response('[]', { status: 200 });
			})
		);
		await api.sites();
		expect(urls).toEqual(['http://cp.test/api/v1/sites']);
	});
});
