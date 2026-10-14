/** Shared, rune-based UI state: selected site and time range. */
import type { TimeRange } from './types';

export const ui = $state({
	range: '24h' as TimeRange,
	siteId: 'site_8f3k2m',
	/** Bumped by the header refresh button; the app layout keys the page on it,
	 *  so every data promise on the current page is re-created without a full
	 *  browser reload. */
	refreshTick: 0
});

export function refreshData() {
	ui.refreshTick += 1;
}
