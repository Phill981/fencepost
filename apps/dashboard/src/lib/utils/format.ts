/** Number/date formatting helpers. Data is always set in the mono face. */

export function fmtNum(n: number): string {
	if (Math.abs(n) >= 1_000_000) return trim(n / 1_000_000) + 'M';
	if (Math.abs(n) >= 1_000) return trim(n / 1_000) + 'k';
	return String(Math.round(n));
}

function trim(n: number): string {
	const s = n.toFixed(1);
	return s.endsWith('.0') ? s.slice(0, -2) : s;
}

export function fmtUsd(n: number): string {
	return '$' + n.toLocaleString('en-US', { maximumFractionDigits: 2 });
}

export function fmtPct(n: number): string {
	return `${n}%`;
}

export function timeAgo(iso: string, now: number = Date.now()): string {
	const s = Math.max(0, Math.floor((now - Date.parse(iso)) / 1000));
	if (s < 60) return `${s}s ago`;
	if (s < 3600) return `${Math.floor(s / 60)}m ago`;
	if (s < 86_400) return `${Math.floor(s / 3600)}h ago`;
	return `${Math.floor(s / 86_400)}d ago`;
}

export function shortTime(iso: string): string {
	const d = new Date(iso);
	return d.toISOString().slice(11, 16);
}

export function shortDate(iso: string): string {
	return new Date(iso).toISOString().slice(5, 10).replace('-', '/');
}
