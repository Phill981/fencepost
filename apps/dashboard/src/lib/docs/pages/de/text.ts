/**
 * German text of a docs page, laid over the English page block by block.
 *
 * Only words are translated: a German page lists, per English section, its
 * heading and one entry per block — a string for a paragraph, an array for a
 * list, `{ note }` for a note, `{ head, rows }` for a table, `{ alt, caption }`
 * for a diagram — and `null` where the English block is a code sample, which
 * stays as it is (`{ codeTitle }` translates only the caption above it). Anchors stay the English ones, so links survive a language
 * switch. de.test.ts checks the shapes line up.
 */
import { sectionId } from '../../content';
import type { Block, DocPage } from '../../types';

export type BlockText =
	| string
	| string[]
	| { note: string }
	| { head: string[]; rows: string[][] }
	| { alt: string; caption?: string }
	| { codeTitle: string }
	| null;

export interface SectionText {
	heading: string;
	blocks: BlockText[];
}

export type PageText = SectionText[];

export class TextMismatch extends Error {}

function overlay(en: Block, de: BlockText, where: string): Block {
	if (en.type === 'code') {
		if (de === null) return en;
		if (typeof de === 'object' && 'codeTitle' in de && en.title)
			return { ...en, title: de.codeTitle };
		throw new TextMismatch(`${where}: code blocks stay English (null or { codeTitle })`);
	}
	if (de === null) throw new TextMismatch(`${where}: ${en.type} needs a text`);
	switch (en.type) {
		case 'p':
			if (typeof de !== 'string') break;
			return { ...en, text: de };
		case 'list':
			if (!Array.isArray(de) || de.length !== en.items.length) break;
			return { ...en, items: de };
		case 'note':
			if (typeof de !== 'object' || !('note' in de)) break;
			return { ...en, text: de.note };
		case 'table':
			if (typeof de !== 'object' || !('head' in de) || de.rows.length !== en.rows.length) break;
			return { ...en, head: de.head, rows: de.rows };
		case 'diagram':
			if (typeof de !== 'object' || !('alt' in de)) break;
			return { ...en, alt: de.alt, caption: de.caption ?? en.caption };
	}
	throw new TextMismatch(`${where}: German text does not fit the English ${en.type}`);
}

/** The English page with German words; throws when the shapes drift apart. */
export function germanPage(
	en: DocPage,
	text: PageText,
	head: { title: string; lead: string; group: string }
): DocPage {
	if (text.length !== en.sections.length)
		throw new TextMismatch(`${en.slug}: ${text.length} sections for ${en.sections.length}`);
	return {
		...en,
		...head,
		sections: en.sections.map((s, i) => {
			const de = text[i];
			const where = `${en.slug} § ${s.heading}`;
			if (de.blocks.length !== s.blocks.length)
				throw new TextMismatch(`${where}: ${de.blocks.length} blocks for ${s.blocks.length}`);
			return {
				heading: de.heading,
				id: sectionId(s),
				blocks: s.blocks.map((b, j) => overlay(b, de.blocks[j], `${where} #${j + 1}`))
			};
		})
	};
}
