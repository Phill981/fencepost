import { error } from '@sveltejs/kit';
import { DIRECTORY_SLUGS, familyBySlug } from '$lib/marketing/directory';
import type { EntryGenerator, PageLoad } from './$types';

// One static, indexable page per catalog family, rendered at build time.
export const prerender = true;
export const ssr = true;

export const entries: EntryGenerator = () => DIRECTORY_SLUGS.map((slug) => ({ slug }));

export const load: PageLoad = ({ params }) => {
	const family = familyBySlug(params.slug);
	if (!family) error(404, 'Unknown crawler family');
	return { slug: params.slug };
};
