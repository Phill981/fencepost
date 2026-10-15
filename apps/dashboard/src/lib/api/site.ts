/**
 * The selected site, shared by every API module.
 *
 * A plain (non-reactive) module so request helpers can read it synchronously;
 * the reactive mirror is `ui.siteId`, which the app layout keys the page on.
 * `switchSite` updates both, store first, so the remounted page's requests
 * already carry the new `?site=`. Persisted in localStorage (best effort —
 * private windows and blocked storage just mean "not remembered").
 */
import { ui } from '../ui.svelte';

export const SITE_STORAGE_KEY = 'fencepost.site';

function storage(): Storage | null {
	try {
		return typeof localStorage === 'undefined' ? null : localStorage;
	} catch {
		return null;
	}
}

function read(): string | null {
	try {
		return storage()?.getItem(SITE_STORAGE_KEY) || null;
	} catch {
		return null;
	}
}

let current: string | null = read();

/** The explicitly selected site id, or null (control plane picks its default). */
export function selectedSite(): string | null {
	return current;
}

/** Set (or clear) the selected site and persist it. */
export function selectSite(id: string | null): void {
	current = id || null;
	try {
		const s = storage();
		if (!s) return;
		if (current) s.setItem(SITE_STORAGE_KEY, current);
		else s.removeItem(SITE_STORAGE_KEY);
	} catch {
		/* storage unavailable: selection lasts for this tab only */
	}
}

/** Re-read the persisted selection (tests; storage changed underneath us). */
export function reloadSelectedSite(): string | null {
	current = read();
	return current;
}

/** Append `site=<id>` to an API path, respecting an existing query string. */
export function withSite(path: string, site: string | null = current): string {
	if (!site) return path;
	const sep = path.includes('?') ? '&' : '?';
	return `${path}${sep}site=${encodeURIComponent(site)}`;
}

/** Select a site everywhere: the request store, then the reactive UI state. */
export function switchSite(id: string): void {
	selectSite(id);
	ui.siteId = id;
}
