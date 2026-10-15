import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const env = vi.hoisted(() => ({}) as Record<string, string | undefined>);
vi.mock('$env/dynamic/public', () => ({ env }));

import {
	canonicalViewQuery,
	NAME_MAX,
	PER_SITE_MAX,
	savedFiltersApi,
	SavedViewError,
	validateName
} from './savedFilters';
import { selectSite } from './site';

function memoryStorage(): Storage {
	const m = new Map<string, string>();
	return {
		get length() {
			return m.size;
		},
		clear: () => m.clear(),
		getItem: (k) => m.get(k) ?? null,
		key: (i) => [...m.keys()][i] ?? null,
		removeItem: (k) => void m.delete(k),
		setItem: (k, v) => void m.set(k, String(v))
	};
}

beforeEach(() => {
	vi.stubGlobal('localStorage', memoryStorage());
	selectSite('site_a');
});
afterEach(() => {
	vi.unstubAllGlobals();
	delete env.PUBLIC_CONTROL_URL;
	selectSite(null);
});

describe('view query + name rules', () => {
	it('keeps only known keys, in a fixed order, without empty values', () => {
		expect(canonicalViewQuery('?dir=asc&cursor=x&cls=human&family=GPTBot&q=&site=s')).toBe(
			'family=GPTBot&cls=human&dir=asc'
		);
	});

	it('trims names and enforces the length cap', () => {
		expect(validateName('  docs   bots ')).toBe('docs bots');
		expect(() => validateName('   ')).toThrow(SavedViewError);
		expect(() => validateName('x'.repeat(NAME_MAX + 1))).toThrow(SavedViewError);
	});
});

describe('local (demo) store', () => {
	it('creates, lists by name, scopes by site and deletes', async () => {
		await savedFiltersApi.create('b view', 'cls=human');
		await savedFiltersApi.create('A view', 'route=/docs/*');
		expect((await savedFiltersApi.list()).map((v) => v.name)).toEqual(['A view', 'b view']);
		await expect(savedFiltersApi.create('a VIEW', '')).rejects.toThrow(/already exists/);
		selectSite('site_b');
		expect(await savedFiltersApi.list()).toEqual([]);
		selectSite('site_a');
		const [first] = await savedFiltersApi.list();
		await savedFiltersApi.remove(first.id);
		expect((await savedFiltersApi.list()).map((v) => v.name)).toEqual(['b view']);
	});

	it('caps views per site', async () => {
		for (let i = 0; i < PER_SITE_MAX; i++) await savedFiltersApi.create(`v${i}`, '');
		await expect(savedFiltersApi.create('one more', '')).rejects.toThrow(/at most/);
	});
});

describe('control plane', () => {
	it('posts the canonical query with ?site= and surfaces server errors', async () => {
		env.PUBLIC_CONTROL_URL = 'http://control.test';
		const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
			if (init?.method === 'POST' && JSON.parse(String(init.body)).name === 'dup') {
				return new Response(JSON.stringify({ detail: 'a saved view named "dup" already exists' }), {
					status: 409
				});
			}
			return new Response(JSON.stringify({ id: 'svf_1', name: 'mine', query: 'cls=human', url }), {
				status: 201
			});
		});
		vi.stubGlobal('fetch', fetchMock);
		const view = await savedFiltersApi.create('mine', 'cls=human&cursor=zzz');
		expect(view.id).toBe('svf_1');
		const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
		expect(url).toBe('http://control.test/api/v1/saved-filters?site=site_a');
		expect(JSON.parse(String(init.body))).toEqual({ name: 'mine', query: 'cls=human' });
		await expect(savedFiltersApi.create('dup', '')).rejects.toThrow('already exists');
		await savedFiltersApi.remove('svf_1');
		const [delUrl, delInit] = fetchMock.mock.calls[2] as [string, RequestInit];
		expect(delInit.method).toBe('DELETE');
		expect(delUrl).toBe('http://control.test/api/v1/saved-filters/svf_1?site=site_a');
	});
});
