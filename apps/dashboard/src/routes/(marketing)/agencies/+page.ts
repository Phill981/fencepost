import { error } from '@sveltejs/kit';
import { SHOW_AGENCIES } from '$lib/marketing/site';

// Static, indexable HTML at build time; the page is interactive after hydration.
// Hidden until the agency channel goes public (SHOW_AGENCIES in $lib/marketing/site).
export const prerender = SHOW_AGENCIES;
export const ssr = true;

export function load() {
	if (!SHOW_AGENCIES) error(404, 'Not found');
}
