import { error } from '@sveltejs/kit';
import { isLocale } from '$lib/i18n';
import { ogCard, ogEntries } from '$lib/marketing/og';
import { renderOgPng } from '$lib/server/og';
import type { EntryGenerator, RequestHandler } from './$types';

// One OG image card per page and language, written as static PNGs at build time.
export const prerender = true;

export const entries: EntryGenerator = () => ogEntries();

export const GET: RequestHandler = async ({ params }) => {
	const card = isLocale(params.lang) ? ogCard(params.key, params.lang) : null;
	if (!card) error(404, 'No such card');
	const png = await renderOgPng(card);
	return new Response(new Uint8Array(png), {
		headers: { 'content-type': 'image/png', 'cache-control': 'public, max-age=3600' }
	});
};
