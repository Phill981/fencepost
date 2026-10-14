/**
 * Pure math for the landing-page globe: sphere tessellation, orthographic
 * projection, and the bezier paths the incoming signals fly along.
 *
 * No canvas, no DOM — everything here is unit-testable. The rendering loop
 * lives in GlobeHero.svelte.
 */

export interface Vec3 {
	x: number;
	y: number;
	z: number;
}

export interface Vec2 {
	x: number;
	y: number;
}

/** One lat/lon quad of the tessellated sphere. Corners are unit vectors. */
export interface Pane {
	corners: [Vec3, Vec3, Vec3, Vec3];
	center: Vec3;
	/** Checkerboard flag used to alternate the pane fill. */
	shaded: boolean;
}

const DEG = Math.PI / 180;

/**
 * Convert spherical coordinates to a point on the unit sphere.
 * lat ∈ [-90, 90] (90 = north pole), lon ∈ [0, 360).
 * Convention: lat 0 / lon 0 faces the viewer (+z), +y is up.
 */
export function sphericalToCartesian(latDeg: number, lonDeg: number): Vec3 {
	const lat = latDeg * DEG;
	const lon = lonDeg * DEG;
	return {
		x: Math.cos(lat) * Math.sin(lon),
		y: Math.sin(lat),
		z: Math.cos(lat) * Math.cos(lon)
	};
}

/**
 * Tessellate the unit sphere into latBands × lonBands quads.
 * The quads touching the poles degenerate into triangles, which is fine for
 * drawing; they are still returned as four-corner panes.
 */
export function tessellate(latBands: number, lonBands: number): Pane[] {
	const panes: Pane[] = [];
	const dLat = 180 / latBands;
	const dLon = 360 / lonBands;
	for (let i = 0; i < latBands; i++) {
		const lat0 = -90 + i * dLat;
		const lat1 = lat0 + dLat;
		for (let j = 0; j < lonBands; j++) {
			const lon0 = j * dLon;
			const lon1 = lon0 + dLon;
			panes.push({
				corners: [
					sphericalToCartesian(lat0, lon0),
					sphericalToCartesian(lat0, lon1),
					sphericalToCartesian(lat1, lon1),
					sphericalToCartesian(lat1, lon0)
				],
				center: sphericalToCartesian((lat0 + lat1) / 2, (lon0 + lon1) / 2),
				shaded: (i + j) % 2 === 0
			});
		}
	}
	return panes;
}

/** Rotate a point around the +y (polar) axis by `angle` radians. */
export function rotateY(p: Vec3, angle: number): Vec3 {
	const c = Math.cos(angle);
	const s = Math.sin(angle);
	return { x: p.x * c + p.z * s, y: p.y, z: -p.x * s + p.z * c };
}

/**
 * Orthographic projection of a unit-sphere point onto the canvas plane.
 * +y (up) maps to −y in screen space.
 */
export function projectOrthographic(p: Vec3, radius: number, cx: number, cy: number): Vec2 {
	return { x: cx + p.x * radius, y: cy - p.y * radius };
}

/**
 * Backface test for the orthographic view down the −z axis: a surface point
 * is visible when it sits on the hemisphere facing the viewer.
 */
export function isVisible(p: Vec3, epsilon = 0): boolean {
	return p.z > epsilon;
}

/** Quadratic bezier point: p0 at t = 0, p1 at t = 1, pulled toward c. */
export function bezierPoint(p0: Vec2, c: Vec2, p1: Vec2, t: number): Vec2 {
	const u = 1 - t;
	return {
		x: u * u * p0.x + 2 * u * t * c.x + t * t * p1.x,
		y: u * u * p0.y + 2 * u * t * c.y + t * t * p1.y
	};
}

/** Vector length, used by the tests and the trail fade. */
export function length(p: Vec3): number {
	return Math.hypot(p.x, p.y, p.z);
}

/**
 * Whether a (possibly lifted) point is hidden behind the unit sphere in the
 * orthographic view: behind the equatorial plane AND inside the disc.
 */
export function isOccluded(p: Vec3): boolean {
	return p.z < 0 && Math.hypot(p.x, p.y) < 1;
}

/** Fixed hub positions at plausible world-city coordinates. */
export const HUBS: Array<{ name: string; lat: number; lon: number }> = [
	{ name: 'Vienna', lat: 48.2, lon: 16.4 },
	{ name: 'Frankfurt', lat: 50.1, lon: 8.7 },
	{ name: 'London', lat: 51.5, lon: -0.1 },
	{ name: 'Amsterdam', lat: 52.4, lon: 4.9 },
	{ name: 'New York', lat: 40.7, lon: -74.0 },
	{ name: 'San Francisco', lat: 37.8, lon: -122.4 },
	{ name: 'São Paulo', lat: -23.6, lon: -46.6 },
	{ name: 'Singapore', lat: 1.4, lon: 103.8 },
	{ name: 'Tokyo', lat: 35.7, lon: 139.7 },
	{ name: 'Sydney', lat: -33.9, lon: 151.2 },
	{ name: 'Mumbai', lat: 19.1, lon: 72.9 },
	{ name: 'Johannesburg', lat: -26.2, lon: 28.0 }
];

/**
 * Spherical linear interpolation between two unit vectors — the great-circle
 * path a signal follows from hub to hub.
 */
export function slerp(a: Vec3, b: Vec3, t: number): Vec3 {
	const dot = Math.min(1, Math.max(-1, a.x * b.x + a.y * b.y + a.z * b.z));
	const omega = Math.acos(dot);
	if (omega < 1e-6) return { ...a };
	const so = Math.sin(omega);
	const ka = Math.sin((1 - t) * omega) / so;
	const kb = Math.sin(t * omega) / so;
	return { x: ka * a.x + kb * b.x, y: ka * a.y + kb * b.y, z: ka * a.z + kb * b.z };
}

/** Angular distance between two unit vectors, in radians. */
export function angleBetween(a: Vec3, b: Vec3): number {
	const dot = Math.min(1, Math.max(-1, a.x * b.x + a.y * b.y + a.z * b.z));
	return Math.acos(dot);
}

/**
 * A point on the raised great-circle arc between two surface points: the
 * slerp position lifted off the sphere by `lift` at the midpoint (sin curve),
 * so the arc is visible against the surface. Endpoints stay on the surface.
 */
export function arcPoint(a: Vec3, b: Vec3, t: number, lift: number): Vec3 {
	const p = slerp(a, b, t);
	const scale = 1 + lift * Math.sin(Math.PI * t);
	return { x: p.x * scale, y: p.y * scale, z: p.z * scale };
}

/**
 * Index of the tessellation pane containing the given surface coordinate,
 * matching the order `tessellate` emits (latitude bands × longitude steps).
 */
export function paneIndexFor(
	latDeg: number,
	lonDeg: number,
	latBands: number,
	lonBands: number
): number {
	const i = Math.min(latBands - 1, Math.max(0, Math.floor((latDeg + 90) / (180 / latBands))));
	const lon = ((lonDeg % 360) + 360) % 360;
	const j = Math.min(lonBands - 1, Math.floor(lon / (360 / lonBands)));
	return i * lonBands + j;
}
