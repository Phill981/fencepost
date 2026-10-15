/**
 * Data region of the selected site (Settings → Data region).
 *
 * The region decides which analytics store the site's events are written to
 * (the decision API routes by the region in the site's license) and read
 * from. The control plane decides whether it can still change and says why
 * not; this module never guesses. Like `./benchmarks.ts`, the mock is served
 * ONLY when no control plane is configured (standalone demo, flagged
 * `demo: true`); on a real deployment a failed load is an honest
 * "unavailable" state and a failed save throws with the server's reason.
 */
import { env } from '$env/dynamic/public';
import { csrfHeaders } from './csrf';
import { withSite } from './site';

const TIMEOUT_MS = 2500;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

export function hasControlPlane(): boolean {
	return baseUrl() !== '';
}

/* Types — mirror apps/control api/regions.py */

export interface RegionOption {
	id: string;
	label: string;
	location: string;
	/** False when this deployment has no analytics store for the region. */
	available: boolean;
}

export interface SiteRegion {
	siteId: string;
	siteName: string;
	region: string;
	editable: boolean;
	lockedReason: string | null;
	/** Region new sites of the org get. */
	orgDefault: string;
	regions: RegionOption[];
	demo?: boolean;
}

export const UNAVAILABLE = 'The data region could not be loaded. Try again in a moment.';

/* Helpers (unit-tested) */

export function regionName(view: SiteRegion, id: string): string {
	const r = view.regions.find((o) => o.id === id);
	return r ? `${r.label} (${r.location})` : id.toUpperCase();
}

/** The plain explanation shown under the control. */
export function explanation(view: SiteRegion): string {
	const where = regionName(view, view.region);
	if (view.editable) {
		return (
			`Events of ${view.siteName} will be stored and read only in ${where}. ` +
			'You can change this until the site key is first used; after that it is fixed.'
		);
	}
	return `Events of ${view.siteName} are stored and read only in ${where}.`;
}

/** The ConfirmLine summary before saving a change. */
export function changeSummary(view: SiteRegion, target: string): string {
	return (
		`Store ${view.siteName}'s events in ${regionName(view, target)} instead of ` +
		`${regionName(view, view.region)}. This becomes permanent once the site key is first used.`
	);
}

/* Demo (standalone dashboard only) */

const DEMO_REGIONS: RegionOption[] = [
	{ id: 'eu', label: 'EU', location: 'Germany / Finland', available: true },
	{ id: 'us', label: 'US', location: 'United States', available: true }
];

let demoRegion = 'eu';

export function resetDemo(): void {
	demoRegion = 'eu';
}

function demoView(): SiteRegion {
	return {
		siteId: 'site_demo',
		siteName: 'Demo site',
		region: demoRegion,
		editable: true,
		lockedReason: null,
		orgDefault: 'eu',
		regions: DEMO_REGIONS,
		demo: true
	};
}

/* Control-plane calls */

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
	const res = await fetch(`${baseUrl()}/api/v1${withSite(path)}`, {
		method,
		signal: AbortSignal.timeout(TIMEOUT_MS),
		credentials: 'include',
		headers: {
			'content-type': 'application/json',
			accept: 'application/json',
			...csrfHeaders(method)
		},
		body: body === undefined ? undefined : JSON.stringify(body)
	});
	if (!res.ok) {
		let detail = `control plane responded ${res.status}`;
		try {
			const j = (await res.json()) as { detail?: unknown };
			if (typeof j.detail === 'string') detail = j.detail;
		} catch {
			/* keep the status message */
		}
		throw new Error(detail);
	}
	return (await res.json()) as T;
}

/** The selected site's region, or null when it could not be loaded. */
export async function fetchSiteRegion(): Promise<SiteRegion | null> {
	if (!hasControlPlane()) return demoView();
	try {
		return await call<SiteRegion>('GET', '/site/region');
	} catch {
		return null;
	}
}

/** Change the region. Throws Error(server reason) when refused. */
export async function saveSiteRegion(region: string): Promise<SiteRegion> {
	if (!hasControlPlane()) {
		demoRegion = region;
		return demoView();
	}
	return call<SiteRegion>('PUT', '/site/region', { region });
}
