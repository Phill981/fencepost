import { error } from '@sveltejs/kit';
import { LANG_ENTRIES } from '$lib/marketing/lang';
import { GUIDES, guideBySlug } from '$lib/resources/guides';
import type { EntryGenerator, PageLoad } from './$types';

export const prerender = true;
export const ssr = true;

export const entries: EntryGenerator = () =>
	LANG_ENTRIES.flatMap((l) => GUIDES.map((g) => ({ ...l, slug: g.slug })));

export const load: PageLoad = ({ params }) => {
	if (!guideBySlug(params.slug)) error(404, 'Unknown guide');
	return { slug: params.slug };
};
