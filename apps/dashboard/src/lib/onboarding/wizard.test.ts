import { describe, expect, it } from 'vitest';
import {
	ONBOARDING_STORAGE_KEY,
	STEPS,
	clearSaved,
	firstEventSeen,
	loadSaved,
	normalizeDomain,
	pickOrg,
	resolveStep,
	save,
	stepState
} from './wizard';

class MemoryStorage {
	data = new Map<string, string>();
	get length() {
		return this.data.size;
	}
	clear() {
		this.data.clear();
	}
	getItem(k: string) {
		return this.data.get(k) ?? null;
	}
	key(i: number) {
		return [...this.data.keys()][i] ?? null;
	}
	removeItem(k: string) {
		this.data.delete(k);
	}
	setItem(k: string, v: string) {
		this.data.set(k, v);
	}
}

const FULL = { orgId: 'org_1', siteId: 'site_1', keyCount: 1 };
const NO_SITE = { orgId: 'org_1', siteId: null, keyCount: 0 };
const NO_KEY = { orgId: 'org_1', siteId: 'site_1', keyCount: 0 };

describe('resolveStep', () => {
	it('follows what exists on the server', () => {
		expect(resolveStep({ orgId: null, siteId: null, keyCount: 0 }, null)).toBe('site');
		expect(resolveStep(NO_SITE, null)).toBe('site');
		expect(resolveStep(NO_KEY, null)).toBe('key');
		expect(resolveStep(FULL, null)).toBe('install');
	});

	it('server state wins over a saved step that is ahead of it', () => {
		expect(resolveStep(NO_SITE, 'wait')).toBe('site');
		expect(resolveStep(NO_KEY, 'install')).toBe('key');
	});

	it('resumes the saved step once everything exists', () => {
		expect(resolveStep(FULL, 'key')).toBe('key');
		expect(resolveStep(FULL, 'install')).toBe('install');
		expect(resolveStep(FULL, 'wait')).toBe('wait');
		expect(resolveStep(FULL, 'plan')).toBe('plan');
		expect(resolveStep(FULL, 'site')).toBe('install');
	});

	it('lands on the plan step when Checkout sent the user back, whatever was saved', () => {
		expect(resolveStep(FULL, null, true)).toBe('plan');
		expect(resolveStep(FULL, 'install', true)).toBe('plan');
		// ...but never ahead of what exists on the server.
		expect(resolveStep(NO_KEY, 'plan', true)).toBe('key');
	});

	it('ends with the plan step', () => {
		expect(STEPS[STEPS.length - 1]).toBe('plan');
	});
});

describe('stepState', () => {
	it('marks earlier steps done', () => {
		expect(stepState('site', 'key')).toBe('done');
		expect(STEPS).not.toContain('org'); // the org comes from sign-up step 2
		expect(stepState('key', 'key')).toBe('current');
		expect(stepState('wait', 'key')).toBe('todo');
	});
});

describe('persistence', () => {
	const saved = { userId: 'usr_1', orgId: 'org_1', siteId: 'site_1', step: 'install' as const };

	it('round-trips per user', () => {
		const store = new MemoryStorage();
		save(saved, store);
		expect(loadSaved('usr_1', store)).toEqual(saved);
		expect(loadSaved('usr_2', store)).toBeNull();
		clearSaved(store);
		expect(loadSaved('usr_1', store)).toBeNull();
	});

	it('ignores garbage and missing storage', () => {
		const store = new MemoryStorage();
		store.setItem(ONBOARDING_STORAGE_KEY, '{not json');
		expect(loadSaved('usr_1', store)).toBeNull();
		store.setItem(ONBOARDING_STORAGE_KEY, JSON.stringify({ userId: 'usr_1', step: 'nope' }));
		expect(loadSaved('usr_1', store)).toBeNull();
		expect(loadSaved('usr_1', null)).toBeNull();
		expect(() => save(saved, null)).not.toThrow();
	});

	it('survives a storage that throws', () => {
		const fail = () => {
			throw new Error('blocked');
		};
		const broken = { getItem: fail, setItem: fail, removeItem: fail } as unknown as Storage;
		expect(loadSaved('usr_1', broken)).toBeNull();
		expect(() => save(saved, broken)).not.toThrow();
		expect(() => clearSaved(broken)).not.toThrow();
	});
});

describe('pickOrg', () => {
	const orgs = [
		{ id: 'a', role: 'member' },
		{ id: 'b', role: 'owner' },
		{ id: 'c', role: 'admin' }
	];
	it('prefers the remembered org, then one the user manages', () => {
		expect(pickOrg(orgs, 'c')?.id).toBe('c');
		expect(pickOrg(orgs, 'gone')?.id).toBe('b');
		expect(pickOrg([{ id: 'a', role: 'member' }], null)?.id).toBe('a');
		expect(pickOrg([], null)).toBeNull();
	});
});

describe('normalizeDomain', () => {
	it.each([
		['example.com', 'example.com'],
		['  https://www.Example.com/path?q=1 ', 'www.example.com'],
		['http://shop.example.com:8080', 'shop.example.com'],
		['example.com.', 'example.com'],
		['localhost', ''],
		['not a domain', ''],
		['', '']
	])('%j → %j', (raw, want) => {
		expect(normalizeDomain(raw)).toBe(want);
	});
});

describe('firstEventSeen', () => {
	const at = '2026-10-15T10:00:00Z';
	it('turns green only on a real heartbeat', () => {
		expect(firstEventSeen({ heartbeat: 'never', lastSeen: null })).toBe(false);
		expect(firstEventSeen({ heartbeat: 'ok', lastSeen: at })).toBe(true);
		expect(firstEventSeen({ heartbeat: 'stale', lastSeen: at })).toBe(true);
		expect(firstEventSeen({ heartbeat: 'ok', lastSeen: at, demo: true })).toBe(false);
	});
});
