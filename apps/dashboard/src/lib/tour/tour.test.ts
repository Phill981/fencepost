import { describe, expect, it } from 'vitest';
import { centreCard, fits, padRect, placeCard, unionRect } from './geometry';
import { TOUR_STEPS } from './steps';
import {
	cacheDone,
	cachedDone,
	clearProgress,
	isReturnPath,
	loadProgress,
	saveProgress,
	shouldAutoStart
} from './persist';
import { catalogue } from '$lib/i18n/catalogue';

class MemoryStorage implements Storage {
	private m = new Map<string, string>();
	get length() {
		return this.m.size;
	}
	clear() {
		this.m.clear();
	}
	getItem(k: string) {
		return this.m.get(k) ?? null;
	}
	key(i: number) {
		return [...this.m.keys()][i] ?? null;
	}
	removeItem(k: string) {
		this.m.delete(k);
	}
	setItem(k: string, v: string) {
		this.m.set(k, v);
	}
}

const viewport = { width: 1440, height: 900 };
const card = { width: 320, height: 180 };

describe('geometry', () => {
	it('unions several rects (the four stat tiles are one spotlight)', () => {
		const u = unionRect([
			{ top: 100, left: 10, width: 50, height: 20 },
			{ top: 90, left: 200, width: 40, height: 60 }
		]);
		expect(u).toEqual({ top: 90, left: 10, width: 230, height: 60 });
		expect(padRect(u, 6)).toEqual({ top: 84, left: 4, width: 242, height: 72 });
	});

	it('places the card on the preferred side when it fits', () => {
		const target = { top: 100, left: 100, width: 200, height: 40 };
		expect(placeCard(target, card, viewport, 'bottom')).toMatchObject({
			placement: 'bottom',
			top: 152,
			left: 100
		});
		expect(placeCard(target, card, viewport, 'right')).toMatchObject({
			placement: 'right',
			left: 312,
			top: 100
		});
	});

	it('flips to the opposite side, then the others, and never leaves the viewport', () => {
		const bottomEdge = { top: 800, left: 100, width: 200, height: 80 };
		expect(placeCard(bottomEdge, card, viewport, 'bottom').placement).toBe('top');
		const rightEdge = { top: 100, left: 1200, width: 220, height: 40 };
		expect(placeCard(rightEdge, card, viewport, 'right').placement).toBe('left');
		const huge = { top: 0, left: 0, width: 1440, height: 900 };
		const p = placeCard(huge, card, viewport, 'top');
		expect(fits(p, viewport, 16)).toBe(true);
	});

	it('centres a card without a target', () => {
		expect(centreCard(card, viewport)).toEqual({ top: 360, left: 560, ...card });
	});
});

describe('steps', () => {
	it('every step has translated texts in both languages', () => {
		for (const s of TOUR_STEPS) {
			expect(catalogue.en[s.title], s.id).toBeTruthy();
			expect(catalogue.de[s.title], s.id).toBeTruthy();
			expect(catalogue.en[s.body], s.id).toBeTruthy();
			expect(catalogue.de[s.body], s.id).toBeTruthy();
		}
		expect(TOUR_STEPS.at(-1)?.target).toBeNull();
	});
});

describe('shouldAutoStart', () => {
	const me = { id: 'usr_1', tour_completed_at: null };
	it('starts once for a signed-in user who has not seen it', () => {
		expect(shouldAutoStart({ mode: 'session', me, path: '/overview', cachedDone: false })).toBe(
			true
		);
	});
	it('never in open lab or mock mode, nor without a user', () => {
		expect(shouldAutoStart({ mode: 'open', me, path: '/overview', cachedDone: false })).toBe(false);
		expect(shouldAutoStart({ mode: 'mock', me, path: '/overview', cachedDone: false })).toBe(false);
		expect(shouldAutoStart({ mode: 'session', me: null, path: '/', cachedDone: false })).toBe(
			false
		);
	});
	it('not when the account or this browser remembers it, or the field is missing', () => {
		expect(
			shouldAutoStart({
				mode: 'session',
				me: { id: 'u', tour_completed_at: '2026-10-19T09:00:00Z' },
				path: '/overview',
				cachedDone: false
			})
		).toBe(false);
		expect(shouldAutoStart({ mode: 'session', me, path: '/overview', cachedDone: true })).toBe(
			false
		);
		expect(
			shouldAutoStart({ mode: 'session', me: { id: 'u' }, path: '/overview', cachedDone: false })
		).toBe(false);
	});
	it('waits out a Checkout or portal return so its banner is read first', () => {
		expect(isReturnPath('/billing?status=success')).toBe(true);
		expect(isReturnPath('/billing?checkout=growth')).toBe(true);
		expect(isReturnPath('/billing')).toBe(false);
		expect(
			shouldAutoStart({ mode: 'session', me, path: '/billing?status=success', cachedDone: false })
		).toBe(false);
	});
});

describe('persistence', () => {
	it('caches done per user', () => {
		const s = new MemoryStorage();
		expect(cachedDone('a', s)).toBe(false);
		cacheDone('a', s);
		expect(cachedDone('a', s)).toBe(true);
		expect(cachedDone('b', s)).toBe(false);
	});
	it('resumes the step for the same user only, within range', () => {
		const s = new MemoryStorage();
		saveProgress({ userId: 'a', index: 3, replay: false }, s);
		expect(loadProgress('a', s)).toEqual({ userId: 'a', index: 3, replay: false });
		expect(loadProgress('b', s)).toBeNull();
		s.setItem('fencepost.tour.progress', JSON.stringify({ userId: 'a', index: 99 }));
		expect(loadProgress('a', s)).toBeNull();
		s.setItem('fencepost.tour.progress', '{broken');
		expect(loadProgress('a', s)).toBeNull();
		clearProgress(s);
		expect(s.length).toBe(0);
	});
});
