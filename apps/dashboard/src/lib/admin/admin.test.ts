import { describe, expect, it } from 'vitest';
import { translate } from '$lib/i18n/translate';
import { i18n } from '$lib/i18n/locale.svelte';
import type { LegalDoc } from '$lib/legal/types';
import { errorOf } from './api';
import {
	count,
	diffLines,
	diffStats,
	docLines,
	duration,
	eur,
	filterRows,
	lag,
	pageOf,
	pct,
	sortRows,
	toCsv,
	usdMicros,
	type Column
} from './format';
import { blockText, slugId, textBlock } from './legalEdit';

describe('KPI formatting', () => {
	it('money from cents and micro-dollars', () => {
		i18n.locale = 'en';
		expect(eur(17800)).toBe('€178.00');
		expect(eur(0)).toBe('€0.00');
		expect(eur(null)).toBe('—');
		expect(usdMicros(45_000)).toBe('$0.05');
		expect(usdMicros(1_234_560_000)).toBe('$1,234.56');
		i18n.locale = 'de';
		expect(eur(213600)).toBe('2.136,00 €');
		i18n.locale = 'en';
	});

	it('percentages, counts and missing values', () => {
		expect(pct(50)).toBe('50%');
		expect(pct(12.34)).toBe('12.3%');
		expect(pct(null)).toBe('—');
		expect(count(12345)).toBe('12,345');
		expect(count(undefined)).toBe('—');
	});

	it('durations in hours, then days', () => {
		expect(duration(6)).toBe(translate('en', 'admin.hours', { n: '6' }));
		expect(duration(1.25)).toBe(translate('en', 'admin.hours', { n: '1.3' }));
		expect(duration(72)).toBe(translate('en', 'admin.days', { n: '3' }));
		expect(duration(null)).toBe('—');
		expect(lag(30)).toBe(translate('en', 'admin.seconds', { n: '30' }));
		expect(lag(600)).toBe(translate('en', 'admin.minutes', { n: '10' }));
	});
});

type Row = { name: string; n: number | null };
const COLS: Column<Row>[] = [
	{ key: 'name', label: 'Name', value: (r) => r.name },
	{ key: 'n', label: 'N', value: (r) => r.n, numeric: true }
];
const ROWS: Row[] = [
	{ name: 'beta GmbH', n: 2 },
	{ name: 'alpha', n: 10 },
	{ name: '=HYPERLINK("x")', n: null }
];

describe('tables', () => {
	it('search matches every term across columns', () => {
		expect(filterRows(ROWS, COLS, 'BETA').map((r) => r.name)).toEqual(['beta GmbH']);
		expect(filterRows(ROWS, COLS, 'beta 2')).toHaveLength(1);
		expect(filterRows(ROWS, COLS, 'beta 3')).toHaveLength(0);
		expect(filterRows(ROWS, COLS, '  ')).toHaveLength(3);
	});

	it('sorts numbers numerically, blanks last either way', () => {
		expect(sortRows(ROWS, COLS[1], 'desc').map((r) => r.n)).toEqual([10, 2, null]);
		expect(sortRows(ROWS, COLS[1], 'asc').map((r) => r.n)).toEqual([2, 10, null]);
		expect(sortRows(ROWS, COLS[0], 'asc')[0].name).toBe('=HYPERLINK("x")');
	});

	it('pages and clamps', () => {
		expect(pageOf([1, 2, 3, 4, 5], 1, 2)).toEqual({ rows: [3, 4], pages: 3 });
		expect(pageOf([1, 2, 3], 9, 2)).toEqual({ rows: [3], pages: 2 });
		expect(pageOf([], 0, 25)).toEqual({ rows: [], pages: 1 });
	});

	it('CSV quotes, escapes and defuses formulas', () => {
		const csv = toCsv(COLS, [...ROWS, { name: 'a,"b"\nc', n: 1 }]);
		expect(csv.split('\r\n')).toEqual([
			'Name,N',
			'beta GmbH,2',
			'alpha,10',
			`"'=HYPERLINK(""x"")",`,
			'"a,""b""\nc",1',
			''
		]);
	});
});

const DOC: LegalDoc = {
	title: 'Privacy',
	lead: 'Lead',
	sections: [
		{
			id: 'a',
			heading: 'One',
			blocks: [
				{ type: 'p', text: 'Hello' },
				{ type: 'list', items: ['x', 'y'] },
				{ type: 'rows', rows: [['Name', 'Zaun']] }
			]
		}
	]
};

describe('editor diff', () => {
	it('flattens a document into lines', () => {
		expect(docLines(DOC)).toEqual([
			'# Privacy',
			'Lead',
			'## One  {#a}',
			'Hello',
			'- x',
			'- y',
			'| Name | Zaun |'
		]);
	});

	it('shows added, removed and kept lines in order', () => {
		const after = structuredClone(DOC);
		after.sections[0].blocks[0] = { type: 'p', text: 'Hello world' };
		after.sections[0].blocks.push({ type: 'note', text: 'New' });
		const diff = diffLines(docLines(DOC), docLines(after));
		expect(diff.filter((d) => d.op !== 'same')).toEqual([
			{ op: 'del', text: 'Hello' },
			{ op: 'add', text: 'Hello world' },
			{ op: 'add', text: '> New' }
		]);
		expect(diffStats(diff)).toEqual({ added: 2, removed: 1 });
		expect(diffLines(['a'], ['a'])).toEqual([{ op: 'same', text: 'a' }]);
		expect(diffLines([], ['a'])).toEqual([{ op: 'add', text: 'a' }]);
	});

	it('round-trips blocks through their text form', () => {
		for (const b of DOC.sections[0].blocks) expect(textBlock(b.type, blockText(b))).toEqual(b);
		expect(textBlock('rows', 'A | b | c\nno pipe')).toEqual({
			type: 'rows',
			rows: [
				['A', 'b | c'],
				['no pipe', '']
			]
		});
		expect(textBlock('list', 'one\n\n two ')).toEqual({ type: 'list', items: ['one', 'two'] });
	});

	it('makes section ids', () => {
		expect(slugId('7. Ihre Rechte & Beschwerde', [])).toBe('7-ihre-rechte-beschwerde');
		expect(slugId('Größe', ['grosse'])).toBe('grosse-2');
		expect(slugId('!!!', [])).toBe('section');
	});
});

describe('errors', () => {
	it('reads the shell codes from the control plane', () => {
		const e = errorOf(403, { detail: { code: 'mfa_required', message: 'Confirm' } });
		expect([e.status, e.code, e.message]).toEqual([403, 'mfa_required', 'Confirm']);
		expect(errorOf(409, { detail: 'Nope' }).message).toBe('Nope');
		expect(errorOf(422, { detail: [{ msg: 'bad' }] }).code).toBe('validation');
	});
});
