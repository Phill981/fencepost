/**
 * Client-side docs search over page titles and section headings.
 * Pure and synchronous: the index is a few dozen strings.
 */
import { sectionId } from './content';
import type { DocPage } from './types';

export interface SearchEntry {
	slug: string;
	pageTitle: string;
	/** Section heading, absent for the page itself. */
	heading?: string;
	anchor?: string;
}

export interface SearchHit extends SearchEntry {
	score: number;
}

export function buildIndex(pages: DocPage[]): SearchEntry[] {
	const out: SearchEntry[] = [];
	for (const p of pages) {
		out.push({ slug: p.slug, pageTitle: p.title });
		for (const s of p.sections) {
			out.push({ slug: p.slug, pageTitle: p.title, heading: s.heading, anchor: sectionId(s) });
		}
	}
	return out;
}

function normalize(s: string): string {
	return s
		.toLowerCase()
		.replace(/[^\p{L}\p{N}.+/]+/gu, ' ')
		.trim();
}

/**
 * Score one text against the query terms: 0 unless every term occurs.
 * Exact match > prefix > word-start > substring.
 */
function scoreText(text: string, query: string, terms: string[]): number {
	const t = normalize(text);
	if (!terms.every((term) => t.includes(term))) return 0;
	if (t === query) return 100;
	if (t.startsWith(query)) return 80;
	const words = t.split(' ');
	const wordStarts = terms.every((term) => words.some((w) => w.startsWith(term)));
	return wordStarts ? 60 : 40;
}

/** Ranked hits for `query`; titles outrank headings at equal match quality. Empty query → []. */
export function searchDocs(index: SearchEntry[], query: string, limit = 8): SearchHit[] {
	const q = normalize(query);
	if (!q) return [];
	const terms = q.split(' ');
	const hits: SearchHit[] = [];
	for (const e of index) {
		const score = e.heading
			? scoreText(e.heading, q, terms)
			: // a page title gets a bonus so it ranks above its own sections
				scoreText(e.pageTitle, q, terms) * 1.25;
		if (score > 0) hits.push({ ...e, score });
	}
	hits.sort(
		(a, b) =>
			b.score - a.score ||
			(a.heading ?? '').length - (b.heading ?? '').length ||
			a.pageTitle.localeCompare(b.pageTitle)
	);
	return hits.slice(0, limit);
}

export function hitHref(hit: SearchEntry): string {
	return `/docs/${hit.slug}${hit.anchor ? `#${hit.anchor}` : ''}`;
}
