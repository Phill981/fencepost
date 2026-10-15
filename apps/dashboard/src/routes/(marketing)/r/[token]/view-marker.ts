/**
 * The `?view=1` marker the link-preview page adds when it hands a browser to
 * the SPA (apps/control services/report_render.py). Returns the URL without
 * it, or null when there is nothing to strip.
 */
export const VIEW_MARKER = 'view';

export function viewMarkerStripped(url: URL): URL | null {
	if (!url.searchParams.has(VIEW_MARKER)) return null;
	const next = new URL(url);
	next.searchParams.delete(VIEW_MARKER);
	return next;
}
