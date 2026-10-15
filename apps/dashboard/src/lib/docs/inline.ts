/** Inline text → segments: `code`, **bold**, [label](href). No HTML involved. */

export type Segment =
	| { kind: 'text'; text: string }
	| { kind: 'code'; text: string }
	| { kind: 'bold'; text: string }
	| { kind: 'link'; text: string; href: string };

const TOKEN = /`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g;

export function parseInline(src: string): Segment[] {
	const out: Segment[] = [];
	let last = 0;
	for (const m of src.matchAll(TOKEN)) {
		const at = m.index ?? 0;
		if (at > last) out.push({ kind: 'text', text: src.slice(last, at) });
		if (m[1] !== undefined) out.push({ kind: 'code', text: m[1] });
		else if (m[2] !== undefined) out.push({ kind: 'bold', text: m[2] });
		else out.push({ kind: 'link', text: m[3], href: m[4] });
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
