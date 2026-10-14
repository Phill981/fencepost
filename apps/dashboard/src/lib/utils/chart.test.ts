import { describe, expect, it } from 'vitest';
import { clampTooltip, nearestIndex, niceMax, stackSegments } from './chart';

describe('stackSegments', () => {
	it('keeps stack boundaries true to the data', () => {
		const segs = stackSegments([10, 20, 30], 2, 200, 2);
		// bottom segment starts at the baseline
		expect(segs[0].y + segs[0].h).toBe(200);
		// top of the stack sits at baseline - total*scale
		expect(segs[2].y).toBe(200 - 60 * 2);
	});

	it('carves a 2px surface gap out of every segment below another', () => {
		const segs = stackSegments([10, 20, 30], 2, 200, 2);
		expect(segs[0].h).toBe(10 * 2 - 2);
		expect(segs[1].h).toBe(20 * 2 - 2);
		// the topmost visible segment keeps its full height
		expect(segs[2].h).toBe(30 * 2);
	});

	it('segments never overlap', () => {
		const segs = stackSegments([5, 0.4, 12, 3], 3, 150, 2).filter((s) => s.h > 0);
		for (let i = 1; i < segs.length; i++) {
			const below = segs[i - 1];
			expect(segs[i].y + segs[i].h).toBeLessThanOrEqual(below.y + 1e-9);
		}
	});

	it('zero values take no space and break no layout', () => {
		const segs = stackSegments([0, 10, 0, 5], 2, 100, 2);
		expect(segs[0].h).toBe(0);
		expect(segs[2].h).toBe(0);
		expect(segs[3].y).toBe(100 - 15 * 2);
	});

	it('keeps tiny segments at least visible instead of negative', () => {
		const segs = stackSegments([0.2, 50], 2, 200, 2);
		expect(segs[0].h).toBeGreaterThan(0);
		expect(segs[0].h).toBeLessThanOrEqual(1);
	});
});

describe('clampTooltip', () => {
	it('prefers right of and above the pointer', () => {
		const p = clampTooltip(100, 100, 50, 30, 400, 300, 12);
		expect(p.left).toBe(112);
		expect(p.top).toBe(100 - 30 - 12);
	});

	it('flips left when it would overflow the right edge', () => {
		const p = clampTooltip(380, 100, 50, 30, 400, 300, 12);
		expect(p.left).toBe(380 - 12 - 50);
	});

	it('drops below the pointer when it would overflow the top', () => {
		const p = clampTooltip(100, 10, 50, 30, 400, 300, 12);
		expect(p.top).toBe(22);
	});

	it('always stays inside the container', () => {
		for (const [x, y] of [
			[0, 0],
			[400, 300],
			[399, 1],
			[1, 299]
		]) {
			const p = clampTooltip(x, y, 120, 80, 400, 300, 12);
			expect(p.left).toBeGreaterThanOrEqual(0);
			expect(p.top).toBeGreaterThanOrEqual(0);
			expect(p.left + 120).toBeLessThanOrEqual(400);
			expect(p.top + 80).toBeLessThanOrEqual(300);
		}
	});
});

describe('nearestIndex', () => {
	it('snaps to the closest x position', () => {
		expect(nearestIndex([0, 10, 20, 30], 13)).toBe(1);
		expect(nearestIndex([0, 10, 20, 30], 16)).toBe(2);
		expect(nearestIndex([0, 10, 20, 30], -5)).toBe(0);
		expect(nearestIndex([], 5)).toBe(-1);
	});
});

describe('niceMax', () => {
	it('rounds up on a 1-2-5 progression', () => {
		expect(niceMax(7)).toBe(10);
		expect(niceMax(13)).toBe(20);
		expect(niceMax(42)).toBe(50);
		expect(niceMax(100)).toBe(100);
		expect(niceMax(5200)).toBe(10000);
		expect(niceMax(0)).toBe(1);
	});
});
