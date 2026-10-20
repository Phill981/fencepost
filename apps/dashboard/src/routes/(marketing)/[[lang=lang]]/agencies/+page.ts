import { error } from '@sveltejs/kit';
import { LANG_ENTRIES } from '$lib/marketing/lang';
import { SHOW_AGENCIES } from '$lib/marketing/site';
import type { EntryGenerator } from './$types';

// Static, indexable HTML at build time (English and German); interactive after hydration.
// Hidden until the agency channel goes public (SHOW_AGENCIES in $lib/marketing/site).
export const prerender = SHOW_AGENCIES;
export const ssr = true;

export const entries: EntryGenerator = () => LANG_ENTRIES;

export function load() {
	if (!SHOW_AGENCIES) error(404, 'Not found');
}
