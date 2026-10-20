/**
 * The legal editor's text form of a block: one textarea per block. A
 * paragraph or note is its text; a list is one item per line; a rows table
 * is one `label | value` per line (the first `|` splits).
 */
import type { LegalBlock, LegalDoc } from '$lib/legal/types';

export type BlockType = LegalBlock['type'];
export const BLOCK_TYPES: BlockType[] = ['p', 'list', 'rows', 'note'];

export function blockText(b: LegalBlock): string {
	if (b.type === 'list') return b.items.join('\n');
	if (b.type === 'rows') return b.rows.map(([l, v]) => `${l} | ${v}`).join('\n');
	return b.text;
}

export function textBlock(type: BlockType, text: string): LegalBlock {
	const lines = text
		.split('\n')
		.map((l) => l.trim())
		.filter(Boolean);
	if (type === 'list') return { type, items: lines };
	if (type === 'rows') {
		return {
			type,
			rows: lines.map((l) => {
				const i = l.indexOf('|');
				return (i < 0 ? [l, ''] : [l.slice(0, i).trim(), l.slice(i + 1).trim()]) as [
					string,
					string
				];
			})
		};
	}
	return { type, text: text.trim() };
}

export function cloneDoc(doc: LegalDoc): LegalDoc {
	return JSON.parse(JSON.stringify(doc)) as LegalDoc;
}

/** A section id from a heading: lowercase ASCII, digits and dashes. */
export function slugId(heading: string, taken: string[]): string {
	const base =
		heading
			.toLowerCase()
			.normalize('NFKD')
			.replace(/[̀-ͯ]/g, '')
			.replace(/ß/g, 'ss')
			.replace(/[^a-z0-9]+/g, '-')
			.replace(/^-+|-+$/g, '')
			.slice(0, 50) || 'section';
	let id = base;
	for (let n = 2; taken.includes(id); n++) id = `${base}-${n}`;
	return id;
}

export function sameDoc(a: LegalDoc | null | undefined, b: LegalDoc | null | undefined): boolean {
	return JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
}
