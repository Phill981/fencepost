/**
 * The company profile as the admin panel stores it, over the bundled
 * `COMPANY` (./company.ts). Starts as the bundled values (prerender, offline)
 * and updates once `/public/company` answered.
 */
import { browser } from '$app/environment';
import { COMPANY, type Company } from './company';
import { fetchCompany } from './fetchLive';
import { mergeCompany } from './live';

export const liveCompany = $state({ value: COMPANY as Company });

let started = false;

export function loadLiveCompany(): void {
	if (!browser || started) return;
	started = true;
	void fetchCompany().then((c) => {
		if (c) liveCompany.value = mergeCompany(c);
	});
}
