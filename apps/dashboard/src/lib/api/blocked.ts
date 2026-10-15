/**
 * Blocked view: which families the policy blocks/limits, why, and one-click
 * per-family overrides (`family_actions` in the compiled policy).
 *
 * Self-contained on purpose — it carries its own PRNG, anchor and
 * control-plane `get`/`send` helpers (mirroring `./metadata.ts`) so it never
 * races the main api/mock modules. The mock derives from a fixed seed and
 * anchor, so the dashboard demos standalone and tests can assert exact values.
 */
import { labelMap, t } from '$lib/i18n/translate';
import { env } from '$env/dynamic/public';
import type { Action, FamilyGroup, TimeRange } from '../types';
import { ACTION_LABELS, GROUP_LABELS } from '../types';
import { csrfHeaders } from './csrf';
import { withSite } from './site';

/** Fixed anchor so every mock timestamp is deterministic (same instant as mock.ts). */
export const BLOCKED_ANCHOR = Date.parse('2026-10-14T12:00:00Z');

/* ------------------------------------------------------------------ */
/* Types                                                               */
/* ------------------------------------------------------------------ */

/** Where a family's effective action comes from (decision-API precedence). */
export type BlockedSource = 'default' | 'family_override' | `route:${string}`;

/** One actively blocked/limited family in the selected range. */
export interface BlockedFamily {
	/** Decided family id, e.g. "openai:gptbot" (or "spoofed:…" for impersonators). */
	id: string;
	operator: string;
	name: string;
	group: FamilyGroup;
	source: BlockedSource;
	action: Action;
	blockedCount: number;
	limitedCount: number;
	lastSeen: string; // ISO timestamp
}

export interface BlockedAllowlistEntry {
	kind: string;
	value: string;
}

export interface BlockedView {
	range: TimeRange;
	families: BlockedFamily[];
	allowlist: BlockedAllowlistEntry[];
	demo?: boolean;
}

/** One-click override actions ("clear" removes the override). */
export type OverrideAction = 'allow' | 'block' | 'limit' | 'clear';

export const OVERRIDE_ACTIONS: OverrideAction[] = ['allow', 'block', 'limit', 'clear'];

export interface BlockedActionResult {
	ok: boolean;
	family: string;
	action: OverrideAction;
	version: number;
	familyActions?: Record<string, Action>;
	demo?: boolean;
}

/* ------------------------------------------------------------------ */
/* Mapping logic (shared by the page and the mock; unit-tested)        */
/* ------------------------------------------------------------------ */

export function blockedRangeDays(range: TimeRange): number {
	switch (range) {
		case '1h':
			return 1 / 24;
		case '24h':
			return 1;
		case '7d':
			return 7;
		case '30d':
			return 30;
	}
}

const ACTION_VERB = labelMap<Action>({
	allow: 'blocked.verb.allow',
	block: 'blocked.verb.block',
	limit: 'blocked.verb.limit',
	cache: 'blocked.verb.cache',
	tarpit: 'blocked.verb.tarpit'
});

/** Plain-language explanation of why a family gets its action. */
export function sourceLabel(f: Pick<BlockedFamily, 'source' | 'action' | 'group'>): string {
	const verb = ACTION_VERB[f.action] ?? f.action;
	if (f.source === 'family_override') return t('blocked.byOverride', { verb });
	if (f.source.startsWith('route:')) {
		return t('blocked.byRoute', { verb, route: f.source.slice('route:'.length) });
	}
	return t('blocked.byDefault', { verb, group: GROUP_LABELS[f.group].toLowerCase() });
}

/** ~requests/day this family produced in the range (blocked + limited). */
export function perDay(f: Pick<BlockedFamily, 'blockedCount' | 'limitedCount'>, range: TimeRange) {
	return Math.round((f.blockedCount + f.limitedCount) / blockedRangeDays(range));
}

/** The one-line ConfirmLine summary for an override. */
export function confirmSummary(f: BlockedFamily, action: OverrideAction, range: TimeRange): string {
	const volume = t('blocked.perDay', { n: perDay(f, range) });
	if (action === 'clear') return t('blocked.clearSummary', { id: f.id, volume });
	const verb = t(`blocked.opt.${action}`);
	const current = ACTION_LABELS[f.action];
	let overrides: string;
	if (f.source === 'family_override') {
		overrides = t('blocked.replaces', { action: current });
	} else if (f.source.startsWith('route:')) {
		overrides = t('blocked.overridesRoute', {
			route: f.source.slice('route:'.length),
			action: current
		});
	} else {
		overrides = t('blocked.overridesDefault', { action: current });
	}
	return t('blocked.summary', { verb, id: f.id, overrides, volume });
}

/* ------------------------------------------------------------------ */
/* Deterministic mock                                                  */
/* ------------------------------------------------------------------ */

/** mulberry32 — tiny deterministic PRNG (local copy of the house pattern). */
function rng(seed: number): () => number {
	let a = seed >>> 0;
	return () => {
		a |= 0;
		a = (a + 0x6d2b79f5) | 0;
		let t = Math.imul(a ^ (a >>> 15), 1 | a);
		t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
		return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
	};
}

const BLOCKED_DEFS: Array<{
	id: string;
	operator: string;
	name: string;
	group: FamilyGroup;
	source: BlockedSource;
	action: Action;
	blockedPerDay: number;
	limitedPerDay: number;
	lastSeenMinAgo: number;
}> = [
	{
		id: 'openai:gptbot',
		operator: 'OpenAI',
		name: 'GPTBot',
		group: 'ai_training',
		source: 'route:/blog/*',
		action: 'block',
		blockedPerDay: 38_400,
		limitedPerDay: 0,
		lastSeenMinAgo: 3
	},
	{
		id: 'anthropic:claudebot',
		operator: 'Anthropic',
		name: 'ClaudeBot',
		group: 'ai_training',
		source: 'default',
		action: 'block',
		blockedPerDay: 21_700,
		limitedPerDay: 0,
		lastSeenMinAgo: 7
	},
	{
		id: 'bytedance:bytespider',
		operator: 'ByteDance',
		name: 'Bytespider',
		group: 'unverified_automation',
		source: 'default',
		action: 'limit',
		blockedPerDay: 9_800,
		limitedPerDay: 2_100,
		lastSeenMinAgo: 12
	},
	{
		id: 'perplexity:perplexitybot',
		operator: 'Perplexity',
		name: 'PerplexityBot',
		group: 'ai_search',
		source: 'default',
		action: 'limit',
		blockedPerDay: 0,
		limitedPerDay: 6_900,
		lastSeenMinAgo: 5
	},
	{
		id: 'commoncrawl:ccbot',
		operator: 'Common Crawl',
		name: 'CCBot',
		group: 'ai_training',
		source: 'family_override',
		action: 'block',
		blockedPerDay: 4_300,
		limitedPerDay: 0,
		lastSeenMinAgo: 41
	},
	{
		id: 'raw:scrapy',
		operator: 'Unknown',
		name: 'Scrapy',
		group: 'unverified_automation',
		source: 'default',
		action: 'limit',
		blockedPerDay: 0,
		limitedPerDay: 2_800,
		lastSeenMinAgo: 2
	},
	{
		id: 'spoofed:openai:gptbot',
		operator: 'Impersonator',
		name: 'GPTBot (spoofed)',
		group: 'unverified_automation',
		source: 'route:/blog/*',
		action: 'block',
		blockedPerDay: 1_900,
		limitedPerDay: 0,
		lastSeenMinAgo: 26
	}
];

const MOCK_ALLOWLIST: BlockedAllowlistEntry[] = [
	{ kind: 'ua', value: 'UptimeRobot' },
	{ kind: 'ip', value: '198.51.100.0/24' }
];

/** Deterministic Blocked view, scaled to the range. */
export function getBlockedView(range: TimeRange): BlockedView {
	const days = blockedRangeDays(range);
	const rand = rng(5101);
	const families = BLOCKED_DEFS.map((def) => {
		const jitter = 0.92 + rand() * 0.16; // fixed per row, so ranges scale monotonically
		return {
			id: def.id,
			operator: def.operator,
			name: def.name,
			group: def.group,
			source: def.source,
			action: def.action,
			blockedCount: Math.round(def.blockedPerDay * days * jitter),
			limitedCount: Math.round(def.limitedPerDay * days * jitter),
			lastSeen: new Date(BLOCKED_ANCHOR - def.lastSeenMinAgo * 60_000).toISOString()
		};
	})
		.filter((f) => f.blockedCount + f.limitedCount > 0)
		.sort((a, b) => b.blockedCount + b.limitedCount - (a.blockedCount + a.limitedCount));
	return { range, families, allowlist: MOCK_ALLOWLIST, demo: true };
}

/* ------------------------------------------------------------------ */
/* API fetchers (control plane with mock fallback)                      */
/* ------------------------------------------------------------------ */

const TIMEOUT_MS = 2500;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

async function get<T>(path: string, fallback: () => T): Promise<T> {
	const base = baseUrl();
	if (!base) return fallback();
	try {
		const res = await fetch(`${base}/api/v1${withSite(path)}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return (await res.json()) as T;
	} catch {
		return fallback();
	}
}

async function send<T>(path: string, body: unknown, fallback: () => T): Promise<T> {
	const base = baseUrl();
	if (!base) return fallback();
	try {
		const res = await fetch(`${base}/api/v1${withSite(path)}`, {
			method: 'POST',
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: {
				'content-type': 'application/json',
				accept: 'application/json',
				...csrfHeaders('POST')
			},
			body: JSON.stringify(body)
		});
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return (await res.json()) as T;
	} catch {
		return fallback();
	}
}

export const blockedApi = {
	view: (range: TimeRange): Promise<BlockedView> =>
		get(`/blocked?range=${range}`, () => getBlockedView(range)),

	/** Set (or with 'clear' remove) a site-wide per-family override. */
	setAction: (family: string, action: OverrideAction): Promise<BlockedActionResult> =>
		send('/blocked/action', { family, action }, () => ({
			ok: true,
			family,
			action,
			version: 0,
			demo: true
		}))
};
