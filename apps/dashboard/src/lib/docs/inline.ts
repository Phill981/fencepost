/** Inline text → segments: `code`, **bold**, [label](href). No HTML involved. */

export type Segment =
	| { kind: 'text'; text: string }
	| { kind: 'code'; text: string }
	| { kind: 'bold'; text: string }
	| { kind: 'link'; text: string; href: string };

const TOKEN = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g;

/**
 * Link targets the texts may use: https, mailto, an anchor or a path on this
 * site. Legal texts are edited in the admin panel and filled with company
 * values, so anything else (javascript:, data:, //host, /\host) is shown as
 * its label only. Mirrors `safe_href` in apps/control services/legal.py.
 */
export function safeHref(href: string): boolean {
	// eslint-disable-next-line no-control-regex
	if (/[\x00-\x20\\\x7f]/.test(href)) return false;
	return /^(https:\/\/[^/]|mailto:[^/]|#|\/(?!\/)|\/$)/i.test(href);
}

export function parseInline(src: string): Segment[] {
	const out: Segment[] = [];
	let last = 0;
	for (const m of src.matchAll(TOKEN)) {
		const at = m.index ?? 0;
		if (at > last) out.push({ kind: 'text', text: src.slice(last, at) });
		if (m[1] !== undefined) out.push({ kind: 'code', text: m[1] });
		else if (m[2] !== undefined) out.push({ kind: 'bold', text: m[2] });
		else if (safeHref(m[4])) out.push({ kind: 'link', text: m[3], href: m[4] });
		else out.push({ kind: 'text', text: m[3] });
		last = at + m[0].length;
	}
	if (last < src.length) out.push({ kind: 'text', text: src.slice(last) });
	return out;
}

/** Anchor id for a heading: lowercase, ascii words joined by dashes. */
export function slugify(heading: string): string {
	return heading
		.toLowerCase()
		.replace(/[`*]/g, '')
		.replace(/[^a-z0-9]+/g, '-')
		.replace(/^-+|-+$/g, '');
}
