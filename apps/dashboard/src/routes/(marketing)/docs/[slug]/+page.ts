import { error } from '@sveltejs/kit';
import { getPage, prevNext } from '$lib/docs/content';
import type { PageLoad } from './$types';

export const load: PageLoad = ({ params }) => {
	const doc = getPage(params.slug);
	if (!doc) error(404, 'No such docs page');
	return { doc, ...prevNext(doc.slug) };
};
