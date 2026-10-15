/**
 * Tiny readers over the repo's README files, so reference tables and
 * snippets on the docs site are lifted verbatim from the source of truth
 * instead of being retyped (and drifting).
 */

/** Lines of the section under `heading` (any level), up to the next heading of the same or higher level. */
export function sectionLines(md: string, heading: string): string[] {
	const lines = md.split('\n');
	let start = -1;
	let level = 0;
	let inFence = false;
	for (let i = 0; i < lines.length; i++) {
		const line = lines[i];
		if (line.trimStart().startsWith('```')) inFence = !inFence;
		if (inFence) continue;
		const m = /^(#{1,6})\s+(.*)$/.exec(line);
		if (!m) continue;
		if (start === -1) {
			if (m[2].trim() === heading) {
				start = i + 1;
				level = m[1].length;
			}
		} else if (m[1].length <= level) {
			return lines.slice(start, i);
		}
	}
	if (start === -1) throw new Error(`heading not found: ${heading}`);
	return lines.slice(start);
}

/** Split a markdown table row on unescaped pipes; `\|` becomes a literal pipe. */
export function splitRow(row: string): string[] {
	const trimmed = row.trim().replace(/^\|/, '').replace(/\|$/, '');
	const cells: string[] = [];
	let cur = '';
	for (let i = 0; i < trimmed.length; i++) {
		const ch = trimmed[i];
		if (ch === '\\' && trimmed[i + 1] === '|') {
			cur += '|';
			i++;
		} else if (ch === '|') {
			cells.push(cur.trim());
			cur = '';
		} else {
			cur += ch;
		}
	}
	cells.push(cur.trim());
	return cells;
}

export interface Table {
	head: string[];
	rows: string[][];
}

/** The `index`-th pipe table in the section under `heading`. */
export function tableUnder(md: string, heading: string, index = 0): Table {
	const lines = sectionLines(md, heading);
	const tables: string[][] = [];
	let cur: string[] | null = null;
	for (const line of lines) {
		if (line.trim().startsWith('|')) {
			if (!cur) tables.push((cur = []));
			cur.push(line);
		} else {
			cur = null;
		}
	}
	const t = tables[index];
	if (!t || t.length < 2) throw new Error(`table ${index} not found under: ${heading}`);
	const [head, , ...rows] = t.map(splitRow);
	return { head, rows };
}

/** The `index`-th fenced code block in the section under `heading`, with any common indent removed. */
export function codeUnder(md: string, heading: string, index = 0): string {
	const lines = sectionLines(md, heading);
	const blocks: string[][] = [];
	let cur: string[] | null = null;
	let indent = 0;
	for (const line of lines) {
		const fence = /^(\s*)```/.exec(line);
		if (fence) {
			if (cur) {
				blocks.push(cur);
				cur = null;
			} else {
				cur = [];
				indent = fence[1].length;
			}
		} else if (cur) {
			cur.push(line.slice(Math.min(indent, line.length - line.trimStart().length)));
		}
	}
	const b = blocks[index];
	if (!b) throw new Error(`code block ${index} not found under: ${heading}`);
	return b.join('\n');
}
