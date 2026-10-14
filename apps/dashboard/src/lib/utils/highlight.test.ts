import { describe, expect, it } from 'vitest';
import { highlight } from './highlight';

describe('highlight', () => {
	it('escapes HTML before adding markup', () => {
		expect(highlight('a < b && c > d', 'ts')).toBe('a &lt; b &amp;&amp; c &gt; d');
	});

	it('wraps line comments', () => {
		expect(highlight('// hi\nx', 'ts')).toBe('<span class="tok-comment">// hi</span>\nx');
		expect(highlight('# hi', 'python')).toBe('<span class="tok-comment"># hi</span>');
	});

	it('does not treat // as a comment in python or # in ts', () => {
		expect(highlight('x // y', 'python')).not.toContain('tok-comment');
		expect(highlight('x # y', 'ts')).not.toContain('tok-comment');
	});

	it('wraps strings, including escapes, and escapes their content', () => {
		expect(highlight(`'a<b'`, 'ts')).toBe(`<span class="tok-string">'a&lt;b'</span>`);
		expect(highlight(`"a\\"b"`, 'ts')).toBe(`<span class="tok-string">"a\\"b"</span>`);
	});

	it('wraps keywords but not identifiers containing them', () => {
		const out = highlight('import importer', 'ts');
		expect(out).toBe('<span class="tok-keyword">import</span> importer');
	});

	it('does not highlight inside comments or strings', () => {
		expect(highlight('// import x', 'ts')).toBe('<span class="tok-comment">// import x</span>');
		expect(highlight(`'import'`, 'ts')).toBe(`<span class="tok-string">'import'</span>`);
	});

	it('round-trips the plain text (tags stripped equals escaped input)', () => {
		const code = `import { fencepost } from '@fencepost/next';\n// comment\nconst x = "y";`;
		const stripped = highlight(code, 'ts').replace(/<\/?span[^>]*>/g, '');
		expect(stripped).toBe(code.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'));
	});
});
