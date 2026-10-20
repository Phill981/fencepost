/** Number/date formatting helpers. Data is always set in the mono face; every
 *  helper follows the UI locale (src/lib/i18n). */
import { i18n, intlTag } from '$lib/i18n/locale.svelte';
import { t } from '$lib/i18n/translate';

const cache = new Map<string, Intl.NumberFormat>();

/* The account's time zone (Settings → Language and region); undefined = the
   browser's. Set by the app shell from /auth/me and by Settings on a change. */
let displayZone: string | undefined;

export function setDisplayTimeZone(zone: string | null | undefined): void {
	displayZone = zone || undefined;
}

function zoned(opts: Intl.DateTimeFormatOptions): Intl.DateTimeFormatOptions {
	return displayZone && !opts.timeZone ? { timeZone: displayZone, ...opts } : opts;
}

function nf(opts: Intl.NumberFormatOptions = {}): Intl.NumberFormat {
	const tag = intlTag();
	const key = tag + JSON.stringify(opts);
	let f = cache.get(key);
	if (!f) cache.set(key, (f = new Intl.NumberFormat(tag, opts)));
	return f;
}

/** Compact count: 950 · 1.2k · 3.4M (German: 1,2k · 3,4 Mio.; "Tsd." is too
 *  wide for chart axes and stat tiles). The space is non-breaking. */
export function fmtNum(n: number): string {
	const de = i18n.locale === 'de';
	if (Math.abs(n) >= 1_000_000) return trim(n / 1_000_000) + (de ? '\u00a0Mio.' : 'M');
	if (Math.abs(n) >= 1_000) return trim(n / 1_000) + 'k';
	return String(Math.round(n));
}

function trim(n: number): string {
	return nf({ maximumFractionDigits: 1 }).format(Math.round(n * 10) / 10);
}

/** Full count with grouping: 12,345 / 12.345. */
export function fmtInt(n: number): string {
	return nf({ maximumFractionDigits: 0 }).format(n);
}

/** Decimal with up to `digits` fraction digits. */
export function fmtDec(n: number, digits = 2): string {
	return nf({ maximumFractionDigits: digits }).format(n);
}

export function fmtUsd(n: number): string {
	return fmtMoney(n, 'USD', { maximumFractionDigits: 2 });
}

/** Currency amount in major units: $1,234.50 / 1.234,50 $. */
export function fmtMoney(n: number, currency: string, opts: Intl.NumberFormatOptions = {}): string {
	return nf({ style: 'currency', currency, currencyDisplay: 'narrowSymbol', ...opts }).format(n);
}

/** `n` is already a percentage (12.5 → "12.5%" / "12,5 %"). */
export function fmtPct(n: number, digits = 1): string {
	return nf({ style: 'percent', maximumFractionDigits: digits }).format(n / 100);
}

export function timeAgo(iso: string, now: number = Date.now()): string {
	const s = Math.max(0, Math.floor((now - Date.parse(iso)) / 1000));
	if (s < 60) return t('time.agoSeconds', { n: s });
	if (s < 3600) return t('time.agoMinutes', { n: Math.floor(s / 60) });
	if (s < 86_400) return t('time.agoHours', { n: Math.floor(s / 3600) });
	return t('time.agoDays', { n: Math.floor(s / 86_400) });
}

/** HH:MM in UTC (chart buckets are UTC). */
export function shortTime(iso: string): string {
	const d = new Date(iso);
	return d.toISOString().slice(11, 16);
}

/** Day and month in UTC: 16/10 · 16.10. */
export function shortDate(iso: string): string {
	return new Date(iso).toLocaleDateString(intlTag(), {
		day: '2-digit',
		month: '2-digit',
		timeZone: 'UTC'
	});
}

/** A calendar date: 16 Oct 2026 · 16. Okt. 2026. */
export function fmtDate(iso: string | Date, opts: Intl.DateTimeFormatOptions = {}): string {
	const d = typeof iso === 'string' ? new Date(iso) : iso;
	return d.toLocaleDateString(
		intlTag(),
		zoned({
			day: 'numeric',
			month: 'short',
			year: 'numeric',
			...opts
		})
	);
}

/** Date and time: 16 Oct 2026, 14:05 · 16.10.2026, 14:05. */
export function fmtDateTime(iso: string | Date, opts?: Intl.DateTimeFormatOptions): string {
	const d = typeof iso === 'string' ? new Date(iso) : iso;
	return d.toLocaleString(intlTag(), zoned(opts ?? { dateStyle: 'medium', timeStyle: 'short' }));
}

/** Clock time, 24h: 14:05:09. */
export function fmtClock(iso: string | Date): string {
	const d = typeof iso === 'string' ? new Date(iso) : iso;
	return d.toLocaleTimeString(intlTag(), zoned({ hour12: false }));
}

/** Country name for an ISO 3166 code in the UI language ("DE" → Germany / Deutschland). */
export function countryName(code: string, fallback = code): string {
	try {
		return (
			new Intl.DisplayNames([intlTag()], { type: 'region' }).of(code.toUpperCase()) ?? fallback
		);
	} catch {
		return fallback;
	}
}
