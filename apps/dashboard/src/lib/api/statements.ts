/**
 * Pay-per-crawl stage 0: monthly statements per crawler operator, with receipts.
 *
 * `GET /api/v1/monetize/statements?month=` and
 * `GET /api/v1/monetize/statements/{month}/{operator}?offset=&limit=` on the
 * control plane (apps/control services/crawl_statements.py). NOTHING IS
 * SETTLED: a statement is what the site would bill one operator for one UTC
 * month — a negotiation basis and evidence for the owner's own invoice. Only
 * Web Bot Auth signed, verified, charged requests are billable; everything
 * else is reported separately. Amounts are integer micro-dollars.
 *
 * The CSV and PDF exports are plain links (the session cookie travels, like
 * the analytics-check CSV). The offline mock mirrors the control plane's demo
 * and answers only without a control plane (unit tests).
 */
import { env } from '$env/dynamic/public';
import { t } from '$lib/i18n/translate';
import { fmtInt, fmtMoney } from '$lib/utils/format';
import { withSite } from './site';
import { liveGet } from './live';

/* ------------------------------------------------------------------ */
/* Types (mirror apps/control services/crawl_statements.py)            */
/* ------------------------------------------------------------------ */

export interface Money {
	micros: number;
	usd: number;
}

export interface StatementLine {
	family: string;
	name: string;
	priceMicros: number;
	priceUsd: number;
	requests: number;
	amount: Money;
}

export interface OperatorStatement {
	operator: string;
	name: string;
	/** Billable (signed, verified, charged) requests = receipts. */
	requests: number;
	lines: StatementLine[];
	gross: Money;
	/** Informational: would apply once settlement is live. */
	commission: Money;
	net: Money;
	/** Charged, but verified by IP range only (no Web Bot Auth signature). */
	unsigned: Money & { requests: number };
	declined402: number;
	wouldCharge: number;
	/** Requests that claimed this operator but could not be verified. */
	unverified: number;
}

export interface UnverifiedClaim {
	family: string;
	name: string;
	operator: string;
	requests: number;
}

export interface StatementsHead {
	month: string;
	from: string;
	to: string;
	inProgress: boolean;
	months: string[];
	currency: 'USD';
	beta: true;
	settlement: 'not_live';
	commissionPct: number;
	demo?: boolean;
}

export interface StatementsView extends StatementsHead {
	operators: OperatorStatement[];
	notBillable: {
		unsigned: Money & { requests: number };
		unverified: UnverifiedClaim[];
		declined402: number;
		wouldCharge: number;
	};
	totals: { requests: number; gross: Money; commission: Money; net: Money; operators: number };
}

export interface Receipt {
	receipt: string;
	ts: string;
	family: string;
	name: string;
	path: string;
	priceMicros: number;
	priceUsd: number;
	currency: string;
}

export interface StatementDetail extends StatementsHead {
	statement: OperatorStatement;
	receipts: Receipt[];
	receiptCount: number;
	offset: number;
	limit: number;
}

export const RECEIPTS_PAGE = 100;

/* ------------------------------------------------------------------ */
/* Formatting                                                          */
/* ------------------------------------------------------------------ */

/** Exact micro-dollar amounts: "$82.40", "$0.006" — never rounded away below a cent. */
export function fmtMicros(micros: number): string {
	return fmtMoney(micros / 1e6, 'USD', { minimumFractionDigits: 2, maximumFractionDigits: 6 });
}

/** "October 2026" in the current locale (the statement month is UTC). */
export function monthLabel(month: string, locale: string): string {
	const [y, m] = month.split('-').map(Number);
	return new Intl.DateTimeFormat(locale, {
		month: 'long',
		year: 'numeric',
		timeZone: 'UTC'
	}).format(new Date(Date.UTC(y, m - 1, 1)));
}

/** "OpenAI requested 41,200 pages from you in October 2026 at $0.002 = $82.40." */
export function summarySentence(op: OperatorStatement, month: string): string {
	const prices = new Set(op.lines.map((l) => l.priceMicros));
	const n = fmtInt(op.requests);
	if (op.lines.length === 0) return t('stmt.summaryNone', { operator: op.name, month });
	if (prices.size === 1)
		return t('stmt.summary', {
			operator: op.name,
			n,
			month,
			price: fmtMicros(op.lines[0].priceMicros),
			amount: fmtMicros(op.gross.micros)
		});
	return t('stmt.summaryMulti', {
		operator: op.name,
		n,
		month,
		amount: fmtMicros(op.gross.micros)
	});
}

/* ------------------------------------------------------------------ */
/* Mock (offline only; mirrors the control plane's demo)               */
/* ------------------------------------------------------------------ */

const COMMISSION_PCT = 15;

// [family, name, operator key, operator name, outcome, signed, price micros, requests]
type MockRow = [string, string, string, string, string, boolean, number, number];
const MOCK_ROWS: MockRow[] = [
	['openai:chatgpt-user', 'ChatGPT-User', 'openai', 'OpenAI', 'charged', true, 2000, 41_200],
	['openai:gptbot', 'GPTBot', 'openai', 'OpenAI', 'charged', false, 2000, 18_400],
	['openai:gptbot', 'GPTBot', 'openai', 'OpenAI', 'payment_required', false, 2000, 9_100],
	['anthropic:claude-user', 'Claude-User', 'anthropic', 'Anthropic', 'charged', true, 2000, 6_350],
	['anthropic:claude-user', 'Claude-User', 'anthropic', 'Anthropic', 'charged', true, 5000, 820],
	['anthropic:claudebot', 'ClaudeBot', 'anthropic', 'Anthropic', 'charged', false, 2000, 12_800],
	[
		'perplexity:perplexity-user',
		'Perplexity-User',
		'perplexity',
		'Perplexity',
		'would_charge',
		false,
		1000,
		3_100
	]
];
const MOCK_UNVERIFIED: UnverifiedClaim = {
	family: 'spoofed:openai:gptbot',
	name: 'GPTBot',
	operator: 'openai',
	requests: 2_900
};

const money = (micros: number): Money => ({ micros, usd: Math.round(micros) / 1e6 });
const commissionOf = (gross: number) => Math.floor((gross * COMMISSION_PCT) / 100);

export function recentMonths(now: Date = new Date(), n = 12): string[] {
	const out: string[] = [];
	let y = now.getUTCFullYear();
	let m = now.getUTCMonth() + 1;
	for (let i = 0; i < n; i++) {
		out.push(`${y}-${String(m).padStart(2, '0')}`);
		if (--m === 0) {
			m = 12;
			y--;
		}
	}
	return out;
}

function head(month: string, now: Date, demo = true): StatementsHead {
	const [y, m] = month.split('-').map(Number);
	const months = recentMonths(now);
	return {
		month,
		from: new Date(Date.UTC(y, m - 1, 1)).toISOString().replace('.000Z', 'Z'),
		to: new Date(Date.UTC(y, m, 1)).toISOString().replace('.000Z', 'Z'),
		inProgress: month === months[0],
		months,
		currency: 'USD',
		beta: true,
		settlement: 'not_live',
		commissionPct: COMMISSION_PCT,
		...(demo ? { demo: true } : {})
	};
}

export function getStatementsMock(month?: string, now: Date = new Date()): StatementsView {
	const key = month ?? recentMonths(now)[0];
	const ops = new Map<string, OperatorStatement>();
	for (const [family, name, op, opName, outcome, signed, price, n] of MOCK_ROWS) {
		let o = ops.get(op);
		if (!o) {
			o = {
				operator: op,
				name: opName,
				requests: 0,
				lines: [],
				gross: money(0),
				commission: money(0),
				net: money(0),
				unsigned: { requests: 0, ...money(0) },
				declined402: 0,
				wouldCharge: 0,
				unverified: 0
			};
			ops.set(op, o);
		}
		if (outcome === 'charged' && signed) {
			o.lines.push({
				family,
				name,
				priceMicros: price,
				priceUsd: price / 1e6,
				requests: n,
				amount: money(n * price)
			});
			o.requests += n;
			o.gross = money(o.gross.micros + n * price);
		} else if (outcome === 'charged') {
			o.unsigned = { requests: o.unsigned.requests + n, ...money(o.unsigned.micros + n * price) };
		} else if (outcome === 'payment_required') o.declined402 += n;
		else if (outcome === 'would_charge') o.wouldCharge += n;
	}
	ops.get(MOCK_UNVERIFIED.operator)!.unverified += MOCK_UNVERIFIED.requests;
	const operators = [...ops.values()].map((o) => {
		const c = commissionOf(o.gross.micros);
		o.lines.sort((a, b) => b.amount.micros - a.amount.micros);
		return { ...o, commission: money(c), net: money(o.gross.micros - c) };
	});
	operators.sort((a, b) => b.gross.micros - a.gross.micros || b.requests - a.requests);
	const gross = operators.reduce((s, o) => s + o.gross.micros, 0);
	const commission = operators.reduce((s, o) => s + o.commission.micros, 0);
	const unsigned = operators.reduce((s, o) => s + o.unsigned.micros, 0);
	return {
		...head(key, now),
		operators,
		notBillable: {
			unsigned: {
				requests: operators.reduce((s, o) => s + o.unsigned.requests, 0),
				...money(unsigned)
			},
			unverified: [MOCK_UNVERIFIED],
			declined402: operators.reduce((s, o) => s + o.declined402, 0),
			wouldCharge: operators.reduce((s, o) => s + o.wouldCharge, 0)
		},
		totals: {
			requests: operators.reduce((s, o) => s + o.requests, 0),
			gross: money(gross),
			commission: money(commission),
			net: money(gross - commission),
			operators: operators.filter((o) => o.requests > 0).length
		}
	};
}

export function getStatementMock(
	month: string,
	operator: string,
	offset = 0,
	limit = RECEIPTS_PAGE,
	now: Date = new Date()
): StatementDetail {
	const view = getStatementsMock(month, now);
	const op = view.operators.find((o) => o.operator === operator) ?? view.operators[0];
	const { from, to } = view;
	const span = Date.parse(to) - Date.parse(from);
	const line = op.lines[0];
	const receipts: Receipt[] = [];
	for (let i = offset; i < Math.min(op.requests, offset + limit); i++) {
		receipts.push({
			receipt: `fpr_demo${String(i).padStart(20, '0')}`,
			ts: new Date(Date.parse(from) + Math.floor(((i + 0.5) * span) / op.requests)).toISOString(),
			family: line.family,
			name: line.name,
			path: `/articles/${((i * 7919) % 4000) + 1}`,
			priceMicros: line.priceMicros,
			priceUsd: line.priceUsd,
			currency: 'USD'
		});
	}
	return {
		...head(view.month, now),
		statement: op,
		receipts,
		receiptCount: op.requests,
		offset,
		limit
	};
}

/* ------------------------------------------------------------------ */
/* Client                                                              */
/* ------------------------------------------------------------------ */

function isStatements(v: unknown): v is StatementsView {
	const o = v as StatementsView | null;
	return !!o && typeof o.month === 'string' && Array.isArray(o.operators) && !!o.totals;
}

function isDetail(v: unknown): v is StatementDetail {
	const o = v as StatementDetail | null;
	return !!o && !!o.statement && Array.isArray(o.receipts);
}

export const statementsApi = {
	list: (month?: string): Promise<StatementsView> =>
		liveGet(
			withSite(`/monetize/statements${month ? `?month=${encodeURIComponent(month)}` : ''}`),
			() => getStatementsMock(month),
			isStatements
		),
	detail: (
		month: string,
		operator: string,
		offset = 0,
		limit = RECEIPTS_PAGE
	): Promise<StatementDetail> =>
		liveGet(
			withSite(
				`/monetize/statements/${encodeURIComponent(month)}/${encodeURIComponent(operator)}?offset=${offset}&limit=${limit}`
			),
			() => getStatementMock(month, operator, offset, limit),
			isDetail
		)
};

/** Path (under /api/v1, with ?site=) of a statement export. */
export function exportPath(
	month: string,
	operator: string,
	format: 'csv' | 'pdf',
	lang: string
): string {
	return withSite(
		`/monetize/statements/${encodeURIComponent(month)}/${encodeURIComponent(operator)}/export?format=${format}&lang=${lang === 'de' ? 'de' : 'en'}`
	);
}

/** Absolute download URL, or null when no control plane is configured. */
export function exportUrl(
	month: string,
	operator: string,
	format: 'csv' | 'pdf',
	lang: string
): string | null {
	const base = (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
	return base ? `${base}/api/v1${exportPath(month, operator, format, lang)}` : null;
}
