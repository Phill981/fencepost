/**
 * Formatting, table and diff helpers of the admin panel. Pure (the locale
 * comes from $lib/i18n), so admin.test.ts covers them.
 */
import { t } from '$lib/i18n/translate';
import { fmtDec, fmtInt, fmtMoney, fmtPct } from '$lib/utils/format';
import type { LegalDoc } from '$lib/legal/types';

/** An amount in cents as euros: 17800 → €178.00. */
export function eur(cents: number | null | undefined): string {
	if (cents === null || cents === undefined) return '—';
	return fmtMoney(cents / 100, 'EUR', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** Micro-dollars (pay-per-crawl ledger) as dollars: 45000 → $0.05. */
export function usdMicros(micros: number | null | undefined): string {
	if (micros === null || micros === undefined) return '—';
	return fmtMoney(micros / 1_000_000, 'USD', { maximumFractionDigits: 2 });
}

/** A percentage, or a dash when there is nothing to divide by. */
export function pct(n: number | null | undefined): string {
	return n === null || n === undefined ? '—' : fmtPct(n, 1);
}

export function count(n: number | null | undefined): string {
	return n === null || n === undefined ? '—' : fmtInt(n);
}

/** A median duration in hours: under two days in hours, else days. */
export function duration(hours: number | null | undefined): string {
	if (hours === null || hours === undefined) return '—';
	if (hours < 48) return t('admin.hours', { n: fmtDec(hours, 1) });
	return t('admin.days', { n: fmtDec(hours / 24, 1) });
}

/** Seconds of lag: "12 s", "4 min", "3 h". */
export function lag(seconds: number | null | undefined): string {
	if (seconds === null || seconds === undefined) return '—';
	if (seconds < 120) return t('admin.seconds', { n: fmtInt(seconds) });
	if (seconds < 7200) return t('admin.minutes', { n: fmtInt(Math.round(seconds / 60)) });
	return t('admin.hours', { n: fmtDec(seconds / 3600, 1) });
}

/* --- tables ------------------------------------------------------------------------ */

export interface Column<T> {
	key: string;
	label: string;
	/** The cell's sortable/searchable/exported value. */
	value: (row: T) => string | number | boolean | null | undefined;
	numeric?: boolean;
}

function norm(v: unknown): string {
	return v === null || v === undefined ? '' : String(v).toLowerCase();
}

export function filterRows<T>(rows: T[], columns: Column<T>[], query: string): T[] {
	const q = query.trim().toLowerCase();
	if (!q) return rows;
	const terms = q.split(/\s+/);
	return rows.filter((row) => {
		const hay = columns.map((c) => norm(c.value(row))).join(' ');
		return terms.every((term) => hay.includes(term));
	});
}

export function sortRows<T>(rows: T[], column: Column<T> | undefined, dir: 'asc' | 'desc'): T[] {
	if (!column) return rows;
	const sign = dir === 'asc' ? 1 : -1;
	return [...rows].sort((a, b) => {
		const x = column.value(a);
		const y = column.value(b);
		if (x === y) return 0;
		if (x === null || x === undefined || x === '') return 1;
		if (y === null || y === undefined || y === '') return -1;
		if (typeof x === 'number' && typeof y === 'number') return (x - y) * sign;
		return String(x).localeCompare(String(y)) * sign;
	});
}

export function pageOf<T>(rows: T[], page: number, size: number): { rows: T[]; pages: number } {
	const pages = Math.max(1, Math.ceil(rows.length / size));
	const p = Math.min(Math.max(page, 0), pages - 1);
	return { rows: rows.slice(p * size, p * size + size), pages };
}

/** RFC 4180 CSV; cells that a spreadsheet would run as a formula are quoted with a `'`. */
export function toCsv<T>(columns: Column<T>[], rows: T[]): string {
	const cell = (v: unknown): string => {
		let s = v === null || v === undefined ? '' : String(v);
		if (/^[=+\-@\t\r]/.test(s)) s = `'${s}`;
		return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
	};
	const lines = [columns.map((c) => cell(c.label)).join(',')];
	for (const row of rows) lines.push(columns.map((c) => cell(c.value(row))).join(','));
	return lines.join('\r\n') + '\r\n';
}

export function downloadCsv(name: string, csv: string): void {
	const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' });
	const url = URL.createObjectURL(blob);
	const a = document.createElement('a');
	a.href = url;
	a.download = name.endsWith('.csv') ? name : `${name}.csv`;
	document.body.append(a);
	a.click();
	a.remove();
	setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/* --- legal diff ----------------------------------------------------------------------- */

/** A legal text as lines, the unit of the editor's diff. */
export function docLines(doc: LegalDoc | null | undefined): string[] {
	if (!doc) return [];
	const out = [`# ${doc.title}`, doc.lead];
	for (const s of doc.sections) {
		out.push(`## ${s.heading}  {#${s.id}}`);
		for (const b of s.blocks) {
			if (b.type === 'p') out.push(b.text);
			else if (b.type === 'note') out.push(`> ${b.text}`);
			else if (b.type === 'list') for (const i of b.items) out.push(`- ${i}`);
			else for (const [l, v] of b.rows) out.push(`| ${l} | ${v} |`);
		}
	}
	return out;
}

export type DiffLine = { op: 'same' | 'add' | 'del'; text: string };

/** Line diff by longest common subsequence (texts here are a few hundred lines). */
export function diffLines(before: string[], after: string[]): DiffLine[] {
	const n = before.length;
	const m = after.length;
	const lcs: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0));
	for (let i = n - 1; i >= 0; i--) {
		for (let j = m - 1; j >= 0; j--) {
			lcs[i][j] =
				before[i] === after[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
		}
	}
	const out: DiffLine[] = [];
	let i = 0;
	let j = 0;
	while (i < n && j < m) {
		if (before[i] === after[j]) {
			out.push({ op: 'same', text: before[i] });
			i++;
			j++;
		} else if (lcs[i + 1][j] >= lcs[i][j + 1]) {
			out.push({ op: 'del', text: before[i++] });
		} else {
			out.push({ op: 'add', text: after[j++] });
		}
	}
	while (i < n) out.push({ op: 'del', text: before[i++] });
	while (j < m) out.push({ op: 'add', text: after[j++] });
	return out;
}

export function diffStats(diff: DiffLine[]): { added: number; removed: number } {
	return {
		added: diff.filter((d) => d.op === 'add').length,
		removed: diff.filter((d) => d.op === 'del').length
	};
}
