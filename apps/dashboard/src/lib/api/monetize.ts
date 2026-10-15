/**
 * Pay-per-crawl (beta): what verified AI crawlers would be billed.
 *
 * `GET /api/v1/monetize?range=` on the control plane aggregates the
 * `crawl_ledger` ClickHouse table the decision API writes (one row per priced
 * request), sample-weighted. NOTHING IS SETTLED: "revenue" is what would be
 * billed; there is no payment provider behind it yet.
 *
 * Self-contained like `./visibility.ts`: its own `get` helper and a
 * deterministic mock (flagged `demo: true`) so the page demos standalone and
 * tests can assert exact values.
 */
import { t } from '$lib/i18n/translate';
import { fmtMoney, fmtPct } from '$lib/utils/format';
import { env } from '$env/dynamic/public';
import type { Action, FamilyGroup, TimeRange } from '../types';
import { withSite } from './site';

/* ------------------------------------------------------------------ */
/* Types (mirror apps/control services/crawl_ledger.py)                */
/* ------------------------------------------------------------------ */

export interface PricingRule {
	scope: 'default' | 'route' | 'family';
	/** Group (default), route pattern (route) or family id (family). */
	target: string;
	group: FamilyGroup | null;
	priceUsd: number | null;
	mode: 'monitor' | 'enforce';
}

export interface Pricing {
	enabled: boolean;
	currency: 'USD';
	defaultPriceUsd: number | null;
	prices: Partial<Record<FamilyGroup, number>>;
	fallback: Action;
	mode: 'monitor' | 'enforce';
	rules: PricingRule[];
}

export interface Protocol {
	status: number;
	priceHeader: string;
	maxPriceHeader: string;
	exactPriceHeader: string;
	chargedHeader: string;
	format: string;
	convention: string;
}

export interface LedgerFamily {
	family: string;
	name: string;
	operator: string;
	group: string;
	verified: boolean;
	requests: number;
	/** Enforced and accepted (crawler-max-price >= price): would be billed. */
	charged: number;
	/** Monitor mode: would have been priced. */
	wouldCharge: number;
	/** Enforced, got HTTP 402 and did not (yet) agree to pay. */
	declined402: number;
	/** Identity not verified: fallback applied, never billable. */
	unverified: number;
	revenueUsd: number;
	wouldRevenueUsd: number;
	declinedUsd: number;
}

export interface LedgerTotals {
	requests: number;
	charged: number;
	wouldCharge: number;
	declined402: number;
	unverified: number;
	revenueUsd: number;
	wouldRevenueUsd: number;
	declinedUsd: number;
	families: number;
	/** charged / (charged + declined402); null when nothing was priced. */
	acceptRate: number | null;
}

export interface MonetizeView {
	range: TimeRange;
	beta: true;
	settlement: 'not_live';
	betaNote: string;
	currency: 'USD';
	pricing: Pricing;
	protocol: Protocol;
	perFamily: LedgerFamily[];
	totals: LedgerTotals;
	demo?: boolean;
	note?: string;
}

/* ------------------------------------------------------------------ */
/* Formatting                                                          */
/* ------------------------------------------------------------------ */

/** A per-request price: "$0.002", "$0.01", "$1". Sub-cent prices keep their digits. */
export function fmtPrice(usd: number | null | undefined): string {
	if (usd === null || usd === undefined || !Number.isFinite(usd)) return '—';
	return fmtMoney(Number(usd.toFixed(6)), 'USD', {
		minimumFractionDigits: 0,
		maximumFractionDigits: 6
	});
}

/**
 * Billed amounts: cents once they reach a dollar ("$1,234.56"), otherwise up
 * to four decimals so a handful of $0.002 requests do not read as "$0".
 */
export function fmtRevenue(usd: number): string {
	if (!Number.isFinite(usd) || usd === 0) return fmtMoney(0, 'USD', { maximumFractionDigits: 0 });
	const abs = Math.abs(usd);
	return fmtMoney(usd, 'USD', {
		minimumFractionDigits: abs >= 1 ? 2 : 0,
		maximumFractionDigits: abs >= 1 ? 2 : 4
	});
}

/** "58%" or "—" when nothing was priced. */
export function fmtRate(rate: number | null): string {
	return rate === null ? '—' : fmtPct(Math.round(rate * 100));
}

/** One line describing a pricing rule, e.g. "/premium/* · AI training". */
export function ruleLabel(rule: PricingRule, groupLabels: Record<string, string>): string {
	if (rule.scope === 'default')
		return t('ppc.ruleDefault', { group: groupLabels[rule.target] ?? rule.target });
	if (rule.scope === 'route')
		return `${rule.target} · ${rule.group ? (groupLabels[rule.group] ?? rule.group) : ''}`;
	return t('ppc.ruleFamily', { target: rule.target });
}

/* ------------------------------------------------------------------ */
/* Mock                                                                */
/* ------------------------------------------------------------------ */

const RANGE_DAYS: Record<TimeRange, number> = { '1h': 1 / 24, '24h': 1, '7d': 7, '30d': 30 };

export const PROTOCOL: Protocol = {
	status: 402,
	priceHeader: 'crawler-price',
	maxPriceHeader: 'crawler-max-price',
	exactPriceHeader: 'crawler-exact-price',
	chargedHeader: 'crawler-charged',
	format: 'USD 0.01',
	convention: 'Cloudflare pay per crawl (no IETF standard yet)'
};

export const BETA_NOTE =
	'Pay-per-crawl is in beta: settlement is not live. Earnings shown are what would be billed — no money moves.';

// [family, name, operator, group, charged/day, 402/day, would/day, price]
const MOCK_FAMILIES: [string, string, string, string, number, number, number, number][] = [
	['openai:gptbot', 'GPTBot', 'OpenAI', 'ai_training', 1840, 3120, 0, 0.002],
	['anthropic:claudebot', 'ClaudeBot', 'Anthropic', 'ai_training', 960, 1410, 0, 0.002],
	['openai:chatgpt-user', 'ChatGPT-User', 'OpenAI', 'ai_agent', 310, 120, 0, 0.005],
	['perplexity:perplexitybot', 'PerplexityBot', 'Perplexity', 'ai_search', 0, 0, 2240, 0.001],
	['commoncrawl:ccbot', 'CCBot', 'Common Crawl', 'ai_training', 0, 2650, 0, 0.002]
];

const round6 = (n: number) => Math.round(n * 1e6) / 1e6;

export function getMonetizeView(range: TimeRange): MonetizeView {
	const days = RANGE_DAYS[range];
	const perFamily: LedgerFamily[] = MOCK_FAMILIES.map(
		([family, name, operator, group, c, d, w, price]) => {
			const charged = Math.round(c * days);
			const declined402 = Math.round(d * days);
			const wouldCharge = Math.round(w * days);
			return {
				family,
				name,
				operator,
				group,
				verified: true,
				requests: charged + declined402 + wouldCharge,
				charged,
				wouldCharge,
				declined402,
				unverified: 0,
				revenueUsd: round6(charged * price),
				wouldRevenueUsd: round6(wouldCharge * price),
				declinedUsd: round6(declined402 * price)
			};
		}
	);
	const spoofed = Math.round(780 * days);
	perFamily.push({
		family: 'spoofed:openai:gptbot',
		name: 'spoofed GPTBot',
		operator: 'unknown',
		group: 'unverified_automation',
		verified: false,
		requests: spoofed,
		charged: 0,
		wouldCharge: 0,
		declined402: 0,
		unverified: spoofed,
		revenueUsd: 0,
		wouldRevenueUsd: 0,
		declinedUsd: 0
	});
	perFamily.sort(
		(a, b) =>
			b.revenueUsd - a.revenueUsd ||
			b.wouldRevenueUsd - a.wouldRevenueUsd ||
			b.requests - a.requests
	);
	return {
		range,
		beta: true,
		settlement: 'not_live',
		betaNote: BETA_NOTE,
		currency: 'USD',
		pricing: {
			enabled: true,
			currency: 'USD',
			defaultPriceUsd: 0.002,
			prices: { ai_search: 0.001, ai_agent: 0.005 },
			fallback: 'block',
			mode: 'enforce',
			rules: [
				{
					scope: 'default',
					target: 'ai_training',
					group: 'ai_training',
					priceUsd: 0.002,
					mode: 'enforce'
				},
				{
					scope: 'default',
					target: 'ai_agent',
					group: 'ai_agent',
					priceUsd: 0.005,
					mode: 'enforce'
				},
				{ scope: 'route', target: '/docs/*', group: 'ai_search', priceUsd: 0.001, mode: 'monitor' }
			]
		},
		protocol: PROTOCOL,
		perFamily,
		totals: ledgerTotals(perFamily),
		demo: true
	};
}

/** Totals over the per-family rows (the control plane sends the same numbers). */
export function ledgerTotals(rows: LedgerFamily[]): LedgerTotals {
	const sum = (k: keyof LedgerFamily) => rows.reduce((s, r) => s + (r[k] as number), 0);
	const charged = sum('charged');
	const declined402 = sum('declined402');
	const payable = charged + declined402;
	return {
		requests: sum('requests'),
		charged,
		wouldCharge: sum('wouldCharge'),
		declined402,
		unverified: sum('unverified'),
		revenueUsd: round6(sum('revenueUsd')),
		wouldRevenueUsd: round6(sum('wouldRevenueUsd')),
		declinedUsd: round6(sum('declinedUsd')),
		families: rows.filter((r) => r.verified).length,
		acceptRate: payable ? Math.round((charged / payable) * 1e4) / 1e4 : null
	};
}

/* ------------------------------------------------------------------ */
/* Client                                                              */
/* ------------------------------------------------------------------ */

const TIMEOUT_MS = 2500;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

function isView(v: unknown): v is MonetizeView {
	const o = v as MonetizeView | null;
	return !!o && Array.isArray(o.perFamily) && !!o.totals && !!o.pricing;
}

async function get<T>(path: string, fallback: () => T, valid: (v: unknown) => v is T): Promise<T> {
	const base = baseUrl();
	if (!base) return fallback();
	try {
		const res = await fetch(`${base}/api/v1${withSite(path)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		const body: unknown = await res.json();
		if (!valid(body)) throw new Error('unexpected monetize payload');
		return body;
	} catch {
		return fallback();
	}
}

export const monetizeApi = {
	view: (range: TimeRange): Promise<MonetizeView> =>
		get(`/monetize?range=${range}`, () => getMonetizeView(range), isView)
};
