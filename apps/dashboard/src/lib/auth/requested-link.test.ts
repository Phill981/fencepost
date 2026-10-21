import { beforeEach, describe, expect, it } from 'vitest';
import { rememberLinkRequest, requestedHere } from './requested-link';

let store: Storage;
beforeEach(() => {
	const data = new Map<string, string>();
	store = {
		getItem: (k: string) => data.get(k) ?? null,
		setItem: (k: string, v: string) => void data.set(k, v),
		removeItem: (k: string) => void data.delete(k),
		clear: () => data.clear(),
		key: () => null,
		get length() {
			return data.size;
		}
	};
});

describe('requested sign-in links', () => {
	it('knows a link this browser asked for, case-insensitively', () => {
		rememberLinkRequest(' Ada@Example.com ', 1_000, store);
		expect(requestedHere('ada@example.com', 2_000, store)).toBe(true);
	});

	it('a link for another address, or nothing asked here, needs the confirm step', () => {
		expect(requestedHere('ada@example.com', 2_000, store)).toBe(false);
		rememberLinkRequest('ada@example.com', 1_000, store);
		expect(requestedHere('attacker@example.com', 2_000, store)).toBe(false);
	});

	it('forgets old requests and survives no storage at all', () => {
		rememberLinkRequest('ada@example.com', 0, store);
		expect(requestedHere('ada@example.com', 21 * 60 * 1000, store)).toBe(false);
		expect(requestedHere('ada@example.com', 0, null)).toBe(false);
	});
});
