import { describe, expect, it } from 'vitest';
import {
	HUBS,
	angleBetween,
	arcPoint,
	bezierPoint,
	isOccluded,
	isVisible,
	length,
	paneIndexFor,
	projectOrthographic,
	rotateY,
	slerp,
	sphericalToCartesian,
	tessellate
} from './globe';

const close = (a: number, b: number) => expect(a).toBeCloseTo(b, 10);

describe('sphericalToCartesian', () => {
	it('maps lat 0 / lon 0 to the point facing the viewer (+z)', () => {
		const p = sphericalToCartesian(0, 0);
		close(p.x, 0);
		close(p.y, 0);
		close(p.z, 1);
	});

	it('maps the poles to ±y', () => {
		const n = sphericalToCartesian(90, 0);
		const s = sphericalToCartesian(-90, 123);
		close(n.y, 1);
		close(s.y, -1);
		close(Math.hypot(n.x, n.z), 0);
	});

	it('always lands on the unit sphere', () => {
		for (const [lat, lon] of [
			[37, 12],
			[-61, 200],
			[0, 359],
			[89, 90]
		]) {
			close(length(sphericalToCartesian(lat, lon)), 1);
		}
	});
});

describe('tessellate', () => {
	it('produces latBands × lonBands panes', () => {
		expect(tessellate(8, 16)).toHaveLength(128);
		expect(tessellate(1, 1)).toHaveLength(1);
		expect(tessellate(6, 12)).toHaveLength(72);
	});

	it('puts every corner and center on the unit sphere', () => {
		for (const pane of tessellate(4, 6)) {
			expect(pane.corners).toHaveLength(4);
			for (const c of pane.corners) close(length(c), 1);
			close(length(pane.center), 1);
		}
	});

	it('alternates the shaded flag along a latitude band', () => {
		const panes = tessellate(2, 4);
		// First band, consecutive longitudes.
		expect(panes[0].shaded).not.toBe(panes[1].shaded);
		expect(panes[1].shaded).not.toBe(panes[2].shaded);
	});
});

describe('rotateY', () => {
	it('rotates +z to +x after a quarter turn', () => {
		const p = rotateY({ x: 0, y: 0, z: 1 }, Math.PI / 2);
		close(p.x, 1);
		close(p.y, 0);
		close(p.z, 0);
	});

	it('preserves length and the y component', () => {
		const p = rotateY(sphericalToCartesian(40, 70), 1.234);
		close(length(p), 1);
		close(p.y, sphericalToCartesian(40, 70).y);
	});
});

describe('projectOrthographic', () => {
	it('projects the facing point to the globe centre', () => {
		const q = projectOrthographic({ x: 0, y: 0, z: 1 }, 100, 200, 150);
		close(q.x, 200);
		close(q.y, 150);
	});

	it('projects the equator edge and the north pole to the rim, y up = screen up', () => {
		const east = projectOrthographic({ x: 1, y: 0, z: 0 }, 100, 200, 150);
		close(east.x, 300);
		close(east.y, 150);
		const north = projectOrthographic({ x: 0, y: 1, z: 0 }, 100, 200, 150);
		close(north.x, 200);
		close(north.y, 50); // up on screen = smaller y
	});
});

describe('isVisible', () => {
	it('is true on the front hemisphere, false on the back', () => {
		expect(isVisible({ x: 0, y: 0, z: 1 })).toBe(true);
		expect(isVisible({ x: 0, y: 0, z: -1 })).toBe(false);
		expect(isVisible({ x: 1, y: 0, z: 0 })).toBe(false); // exactly on the rim
	});

	it('respects the epsilon margin', () => {
		expect(isVisible({ x: 0, y: 0, z: 0.1 }, 0.2)).toBe(false);
		expect(isVisible({ x: 0, y: 0, z: 0.3 }, 0.2)).toBe(true);
	});

	it('matches rotation: a front pane centre rotated half a turn faces away', () => {
		const front = sphericalToCartesian(10, 5);
		expect(isVisible(front)).toBe(true);
		expect(isVisible(rotateY(front, Math.PI))).toBe(false);
	});
});

describe('bezierPoint', () => {
	const p0 = { x: -50, y: 20 };
	const c = { x: 100, y: -80 };
	const p1 = { x: 220, y: 160 };

	it('starts at p0 and ends at p1', () => {
		const a = bezierPoint(p0, c, p1, 0);
		const b = bezierPoint(p0, c, p1, 1);
		close(a.x, p0.x);
		close(a.y, p0.y);
		close(b.x, p1.x);
		close(b.y, p1.y);
	});

	it('is pulled toward the control point at t = 0.5', () => {
		const m = bezierPoint(p0, c, p1, 0.5);
		close(m.x, 0.25 * p0.x + 0.5 * c.x + 0.25 * p1.x);
		close(m.y, 0.25 * p0.y + 0.5 * c.y + 0.25 * p1.y);
	});
});

describe('slerp / arcPoint', () => {
	const a = sphericalToCartesian(48.2, 16.4); // Vienna
	const b = sphericalToCartesian(35.7, 139.7); // Tokyo

	it('slerp hits both endpoints exactly', () => {
		const s0 = slerp(a, b, 0);
		const s1 = slerp(a, b, 1);
		close(s0.x, a.x);
		close(s0.y, a.y);
		close(s0.z, a.z);
		close(s1.x, b.x);
		close(s1.y, b.y);
		close(s1.z, b.z);
	});

	it('slerp stays on the unit sphere along the whole path', () => {
		for (const t of [0.1, 0.25, 0.5, 0.75, 0.9]) close(length(slerp(a, b, t)), 1);
	});

	it('slerp midpoint is equidistant from both endpoints', () => {
		const m = slerp(a, b, 0.5);
		close(angleBetween(a, m), angleBetween(m, b));
	});

	it('arcPoint starts and ends on the surface and lifts the midpoint by `lift`', () => {
		close(length(arcPoint(a, b, 0, 0.3)), 1);
		close(length(arcPoint(a, b, 1, 0.3)), 1);
		close(length(arcPoint(a, b, 0.5, 0.3)), 1.3);
	});
});

describe('hubs and occlusion', () => {
	it('every hub projects inside the globe disc', () => {
		const r = 100;
		for (const hub of HUBS) {
			const p = rotateY(sphericalToCartesian(hub.lat, hub.lon), 1.1);
			const q = projectOrthographic(p, r, 200, 200);
			expect(Math.hypot(q.x - 200, q.y - 200)).toBeLessThanOrEqual(r + 1e-9);
		}
	});

	it('hides points behind the sphere but not lifted points outside the disc', () => {
		expect(isOccluded({ x: 0, y: 0, z: -1 })).toBe(true);
		expect(isOccluded({ x: 0, y: 0, z: 1 })).toBe(false);
		// A lifted arc point swinging past the rim stays visible even with z < 0.
		expect(isOccluded({ x: 1.2, y: 0, z: -0.2 })).toBe(false);
	});
});

describe('paneIndexFor', () => {
	it('matches tessellate ordering: a pane centre maps back to its own index', () => {
		const latBands = 6;
		const lonBands = 12;
		const panes = tessellate(latBands, lonBands);
		// Pane 0 starts at lat −90, lon 0; its centre is at (−75, 15).
		expect(paneIndexFor(-75, 15, latBands, lonBands)).toBe(0);
		// A mid-sphere pane: band 3 (lat 0..30), lon step 5 (150..180) → centre (15, 165).
		expect(paneIndexFor(15, 165, latBands, lonBands)).toBe(3 * lonBands + 5);
		expect(panes).toHaveLength(latBands * lonBands);
	});

	it('clamps the poles and wraps longitude', () => {
		const latBands = 6;
		const lonBands = 12;
		expect(paneIndexFor(90, 0, latBands, lonBands)).toBe(5 * lonBands);
		expect(paneIndexFor(-90, 0, latBands, lonBands)).toBe(0);
		expect(paneIndexFor(0, 375, latBands, lonBands)).toBe(paneIndexFor(0, 15, latBands, lonBands));
		expect(paneIndexFor(0, -15, latBands, lonBands)).toBe(paneIndexFor(0, 345, latBands, lonBands));
	});
});
