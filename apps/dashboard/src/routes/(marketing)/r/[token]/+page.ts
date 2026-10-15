import { fetchPublicReport } from '$lib/api/report';
import type { PageLoad } from './$types';

// The result carries its own not-found / unavailable states so the page can
// render them in house style (and never fall back to mock data on a real
// deployment — see fetchPublicReport).
export const load: PageLoad = async ({ params }) => ({
	result: await fetchPublicReport(params.token)
});
