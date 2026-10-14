import { describe, expect, it } from 'vitest';
import { escapeCsvCell, toCsv } from './csv';

const COLS = [
	{ header: 'family', value: (r: { family: string; n: number }) => r.family },
	{ header: 'requests', value: (r: { family: string; n: number }) => r.n }
];

describe('CSV export', () => {
	it('renders a header row plus one line per record, CRLF-terminated', () => {
		const csv = toCsv(
			[
				{ family: 'GPTBot', n: 41200 },
				{ family: 'ClaudeBot', n: 28400 }
			],
			COLS
		);
		expect(csv).toBe('family,requests\r\nGPTBot,41200\r\nClaudeBot,28400\r\n');
	});

	it('quotes cells containing commas', () => {
		expect(escapeCsvCell('AS15169, Google')).toBe('"AS15169, Google"');
	});

	it('doubles embedded quotes', () => {
		expect(escapeCsvCell('ua "GPTBot/1.0"')).toBe('"ua ""GPTBot/1.0"""');
	});

	it('quotes cells containing newlines', () => {
		expect(escapeCsvCell('line1\nline2')).toBe('"line1\nline2"');
	});

	it('serializes null/undefined as empty cells and leaves plain cells unquoted', () => {
		expect(escapeCsvCell(null)).toBe('');
		expect(escapeCsvCell(undefined)).toBe('');
		expect(escapeCsvCell('plain')).toBe('plain');
		expect(escapeCsvCell(42)).toBe('42');
	});

	it('handles an empty row set (header only)', () => {
		expect(toCsv([], COLS)).toBe('family,requests\r\n');
	});
});
