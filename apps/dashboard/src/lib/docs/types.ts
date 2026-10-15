/**
 * Docs content model. Pages are plain typed data (see ./pages), rendered by
 * DocBlocks.svelte. Inline text supports `code`, **bold** and [links](/x)
 * — see ./inline.ts — and nothing else, so content stays reviewable.
 */

export type CodeLang = 'ts' | 'go' | 'python' | 'ruby' | 'php' | 'sh' | 'json' | 'toml' | 'text';

export type Block =
	| { type: 'p'; text: string }
	| { type: 'list'; items: string[]; ordered?: boolean }
	| { type: 'code'; lang: CodeLang; code: string; title?: string }
	| { type: 'table'; head: string[]; rows: string[][] }
	| { type: 'note'; text: string; tone?: 'info' | 'warn' };

export interface DocSection {
	heading: string;
	/** Anchor id; derived from the heading when omitted. */
	id?: string;
	blocks: Block[];
}

export interface DocPage {
	slug: string;
	title: string;
	/** Sidebar group label. */
	group: string;
	/** One-sentence lead under the title (also used on the index cards). */
	lead: string;
	/** Repo files the page is written from, shown at the bottom. */
	sources: string[];
	sections: DocSection[];
}
