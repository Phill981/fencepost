/** Shared, rune-based UI state: selected site and time range. */
import type { TimeRange } from './types';

export const ui = $state({
	range: '24h' as TimeRange,
	siteId: 'site_8f3k2m'
});
