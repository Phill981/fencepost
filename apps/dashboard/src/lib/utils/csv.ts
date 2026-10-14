/** Client-side CSV export from already-loaded data. */

export type CsvColumn<T> = { header: string; value: (row: T) => unknown };

/** RFC-4180-style escaping: quote when the cell holds a comma, quote or newline. */
export function escapeCsvCell(value: unknown): string {
	const s = value === null || value === undefined ? '' : String(value);
	if (/[",\n\r]/.test(s)) return '"' + s.replaceAll('"', '""') + '"';
	return s;
}

export function toCsv<T>(rows: T[], columns: CsvColumn<T>[]): string {
	const head = columns.map((c) => escapeCsvCell(c.header)).join(',');
	const body = rows.map((r) => columns.map((c) => escapeCsvCell(c.value(r))).join(','));
	return [head, ...body].join('\r\n') + '\r\n';
}

/** Trigger a browser download of a CSV string. No-op outside the browser. */
export function downloadCsv(filename: string, csv: string): void {
	if (typeof document === 'undefined') return;
	const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
	const url = URL.createObjectURL(blob);
	const a = document.createElement('a');
	a.href = url;
	a.download = filename;
	a.click();
	URL.revokeObjectURL(url);
}
