import { error } from '@sveltejs/kit';
import { PAGES, getPage, prevNext } from '$lib/docs/content';
import { LANG_ENTRIES } from '$lib/marketing/lang';
import type { EntryGenerator, PageLoad } from './$types';

// Every docs page as static HTML at build time, English and German (/de).
export const prerender = true;
export const ssr = true;

export const entries: EntryGenerator = () =>
	LANG_ENTRIES.flatMap((l) => PAGES.map((p) => ({ ...l, slug: p.slug })));

export const load: PageLoad = ({ params }) => {
	const doc = getPage(params.slug);
	if (!doc) error(404, 'No such docs page');
	return { doc, ...prevNext(doc.slug) };
};
