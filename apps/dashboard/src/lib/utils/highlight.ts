/**
 * Minimal syntax highlighter for the install snippets.
 *
 * Deliberately tiny instead of a library: two languages, four token kinds,
 * colours drawn from the design tokens (see .tok-* rules where it is used).
 * Output is HTML — input is escaped before any markup is added.
 */

export type Lang = 'ts' | 'python';

const KEYWORDS: Record<Lang, string[]> = {
	ts: [
		'import',
		'from',
		'export',
		'const',
		'default',
		'async',
		'await',
		'return',
		'function',
		'new'
	],
	python: ['import', 'from', 'class', 'def', 'return', 'async', 'await', 'None', 'True', 'False']
};

function escapeHtml(s: string): string {
	return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

/** Highlight `code`, returning HTML with <span class="tok-..."> wrappers. */
export function highlight(code: string, lang: Lang): string {
	const comment = lang === 'python' ? /#[^\n]*/y : /\/\/[^\n]*/y;
	const string = /(["'`])(?:\\.|(?!\1)[^\\\n])*\1/y;
	const word = /[A-Za-z_$][\w$]*/y;
	const keywords = new Set(KEYWORDS[lang]);

	let out = '';
	let i = 0;
	while (i < code.length) {
		comment.lastIndex = string.lastIndex = word.lastIndex = i;
		let m: RegExpExecArray | null;
		if ((m = comment.exec(code))) {
			out += `<span class="tok-comment">${escapeHtml(m[0])}</span>`;
		} else if ((m = string.exec(code))) {
			out += `<span class="tok-string">${escapeHtml(m[0])}</span>`;
		} else if ((m = word.exec(code))) {
			out += keywords.has(m[0]) ? `<span class="tok-keyword">${m[0]}</span>` : escapeHtml(m[0]);
		} else {
			out += escapeHtml(code[i]);
			i += 1;
			continue;
		}
		i += m[0].length;
	}
	return out;
}
