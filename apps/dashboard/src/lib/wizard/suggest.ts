/**
 * Rule-based policy suggestions from observed traffic — the Monitor→Enforce
 * wizard's brain. Everything here is pure and deterministic: the same inputs
 * always produce the same suggestions. There is no ML; every suggestion comes
 * from the documented tables below.
 *
 * THE SUGGESTION RULES
 *
 * 1. Each observed route is classified by its pattern's *shape*
 *    (`classifyRoute`):
 *      - content : first segment is a known content prefix (/blog/*, /docs/*,
 *                  /changelog/*, …)
 *      - api     : /api/*, /graphql, or any pattern containing an /api/
 *                  segment
 *      - asset   : crawler plumbing and static files (sitemap*.xml,
 *                  robots.txt, feeds, /assets/*, /static/*, …)
 *      - other   : everything else (/, /pricing, marketing pages, …)
 *
 * 2. Per shape (`suggestForRoute`):
 *      - content routes → ai_training: block, ai_search: cache,
 *        unverified_automation: limit — suggested as an enforce rule.
 *      - api routes → unverified_automation: limit, ai_agent: allow —
 *        suggested as an enforce rule.
 *      - asset, other, and low-traffic routes (< LOW_TRAFFIC_THRESHOLD
 *        requests/day) → no rule; they stay on the site defaults.
 *
 * 3. One site-defaults suggestion (`SUGGESTED_DEFAULTS`): search_engine allow,
 *    ai_training block, ai_search limit, ai_agent allow,
 *    unverified_automation limit, unknown allow.
 *
 * 4. The site's default_mode is NEVER flipped to enforce by a suggestion —
 *    `buildSuggestedPolicy` keeps the current mode; the wizard only enforces
 *    when the user explicitly opts in (`applySuggestions` with 'enforce').
 *
 * THE EVIDENCE MIX (`deriveGroupMix`)
 *
 * The control plane does not (yet) expose a per-route family-group breakdown,
 * so the wizard derives a *plausible* mix deterministically:
 *   base[g]   = the site-wide requests/day for group g (from `volumes`, or,
 *               when a group has no volume, the summed `requests` of its
 *               families; groups with neither stay 0 — if everything is 0 the
 *               mix is uniform over the groups that have at least one family,
 *               or over all groups when there are no families at all).
 *   shaped[g] = base[g] × AFFINITY[shape][g], a fixed table encoding that
 *               e.g. AI training crawlers favour content while agents and
 *               unverified automation favour APIs.
 *   mix[g]    = shaped[g] normalised to sum to 1.
 * The mix is labelled as an estimate in the UI and only feeds evidence lines
 * ("~41k req/day, 62% AI training crawlers"), never the rules themselves.
 */
import { labelMap, t } from '$lib/i18n/translate';
import type { Action, Family, FamilyGroup, ObservedRoute, PolicyDoc } from '../types';
import { FAMILY_GROUPS } from '../types';
import { fmtNum, fmtPct } from '../utils/format';

export type RouteKind = 'content' | 'api' | 'asset' | 'other';

/** Shares per family group, summing to 1. */
export type GroupMix = Record<FamilyGroup, number>;

export interface Suggestion {
	/** Route pattern, or '' for the site-defaults suggestion. */
	pattern: string;
	kind: RouteKind | 'default';
	/** Plain-language justification shown next to the suggestion. */
	evidence: string;
	/** Suggested rule mode (route suggestions only; 'monitor' for defaults). */
	mode: 'monitor' | 'enforce';
	actions: Partial<Record<FamilyGroup, Action>>;
}

/** Routes below this many requests/day are left to the site defaults. */
export const LOW_TRAFFIC_THRESHOLD = 500;

export const KIND_LABELS = labelMap<RouteKind | 'default'>({
	content: 'wizard.kind.content',
	api: 'wizard.kind.api',
	asset: 'wizard.kind.asset',
	other: 'wizard.kind.other',
	default: 'wizard.kind.default'
});

/** First path segments that mark a route as content-like. */
const CONTENT_SEGMENTS = new Set([
	'blog',
	'docs',
	'doc',
	'changelog',
	'news',
	'articles',
	'article',
	'posts',
	'post',
	'guides',
	'guide',
	'help',
	'kb',
	'learn',
	'customers',
	'case-studies',
	'tutorials',
	'handbook',
	'wiki'
]);

/** First path segments that mark a route as asset-like. */
const ASSET_SEGMENTS = new Set(['assets', 'static', 'images', 'img', 'fonts', 'media', 'cdn']);

/** Well-known crawler plumbing / feed files. */
const ASSET_FILE =
	/(^|\/)(sitemap[^/]*\.xml|robots\.txt|favicon\.ico|feed(\.xml)?|[^/]+\.(rss|atom))$/;

/** Classify a route pattern by shape. Pure; see the module doc for the table. */
export function classifyRoute(pattern: string): RouteKind {
	const p = pattern.trim().toLowerCase().replace(/^\/+/, '');
	if (ASSET_FILE.test(p)) return 'asset';
	const first = p.split('/')[0] ?? '';
	if (ASSET_SEGMENTS.has(first)) return 'asset';
	if (first === 'api' || first === 'graphql' || p.includes('/api/')) return 'api';
	if (CONTENT_SEGMENTS.has(first)) return 'content';
	return 'other';
}

/**
 * Fixed shape → group affinity multipliers for the derived mix. These encode
 * broad crawler behaviour, not measurements: training/search crawlers favour
 * content, agents and unverified automation favour APIs, search engines
 * dominate sitemaps and feeds.
 */
const AFFINITY: Record<RouteKind, Record<FamilyGroup, number>> = {
	content: {
		search_engine: 1.2,
		ai_training: 1.6,
		ai_search: 1.3,
		ai_agent: 0.7,
		unverified_automation: 0.9,
		unknown: 1
	},
	api: {
		search_engine: 0.3,
		ai_training: 0.4,
		ai_search: 0.6,
		ai_agent: 1.8,
		unverified_automation: 1.5,
		unknown: 1
	},
	asset: {
		search_engine: 1.8,
		ai_training: 0.8,
		ai_search: 1.1,
		ai_agent: 0.5,
		unverified_automation: 1,
		unknown: 1
	},
	other: {
		search_engine: 1,
		ai_training: 1,
		ai_search: 1,
		ai_agent: 1,
		unverified_automation: 1,
		unknown: 1
	}
};

/**
 * Derive a plausible, deterministic family-group mix for one route from the
 * site-wide group volumes and family catalog. See the module doc; estimates
 * only — used for evidence lines, never for the rules.
 */
export function deriveGroupMix(
	pattern: string,
	families: Family[],
	volumes: Partial<Record<FamilyGroup, number>>
): GroupMix {
	const kind = classifyRoute(pattern);
	const base = {} as GroupMix;
	for (const g of FAMILY_GROUPS) {
		const v = volumes[g] ?? 0;
		base[g] =
			v > 0 ? v : families.filter((f) => f.group === g).reduce((sum, f) => sum + f.requests, 0);
	}
	if (FAMILY_GROUPS.every((g) => base[g] === 0)) {
		const present = new Set(families.map((f) => f.group));
		for (const g of FAMILY_GROUPS) base[g] = present.size === 0 || present.has(g) ? 1 : 0;
	}
	const shaped = {} as GroupMix;
	let total = 0;
	for (const g of FAMILY_GROUPS) {
		shaped[g] = base[g] * AFFINITY[kind][g];
		total += shaped[g];
	}
	const mix = {} as GroupMix;
	for (const g of FAMILY_GROUPS) mix[g] = total > 0 ? shaped[g] / total : 0;
	return mix;
}

/** Nouns for evidence lines, matching the diff util's phrasing. */
export const EVIDENCE_NOUN = labelMap<FamilyGroup>({
	search_engine: 'diff.noun.search_engine',
	ai_training: 'diff.noun.ai_training',
	ai_search: 'diff.noun.ai_search',
	ai_agent: 'diff.noun.ai_agent',
	unverified_automation: 'diff.noun.unverified_automation',
	unknown: 'diff.noun.unknown'
});

/**
 * The mix's groups as {group, pct} rows, largest first (ties resolve in
 * FAMILY_GROUPS order), zero-share groups dropped.
 */
export function mixSummary(mix: GroupMix): Array<{ group: FamilyGroup; pct: number }> {
	return FAMILY_GROUPS.map((group) => ({ group, pct: Math.round(mix[group] * 100) }))
		.filter((r) => r.pct > 0)
		.sort((a, b) => b.pct - a.pct);
}

/** Per-shape suggested overrides (the rules documented in the module doc). */
const SHAPE_RULES: Partial<
	Record<RouteKind, { mode: 'monitor' | 'enforce'; actions: Partial<Record<FamilyGroup, Action>> }>
> = {
	content: {
		mode: 'enforce',
		actions: { ai_training: 'block', ai_search: 'cache', unverified_automation: 'limit' }
	},
	api: {
		mode: 'enforce',
		actions: { unverified_automation: 'limit', ai_agent: 'allow' }
	}
};

/** The suggested site-default action matrix. */
export const SUGGESTED_DEFAULTS: Record<FamilyGroup, Action> = {
	search_engine: 'allow',
	ai_training: 'block',
	ai_search: 'limit',
	ai_agent: 'allow',
	unverified_automation: 'limit',
	unknown: 'allow'
};

function evidenceFor(route: ObservedRoute, mix: GroupMix): string {
	const top = mixSummary(mix)[0];
	const volume = t('wizard.perDay', { n: fmtNum(route.requestsPerDay) });
	return top
		? t('wizard.evidence', { volume, pct: fmtPct(top.pct), noun: EVIDENCE_NOUN[top.group] })
		: volume;
}

/**
 * Suggest a rule for one observed route, or null when the route should stay
 * on the site defaults (asset/other shapes, or low traffic).
 */
export function suggestForRoute(route: ObservedRoute, mix: GroupMix): Suggestion | null {
	const kind = classifyRoute(route.pattern);
	const rule = SHAPE_RULES[kind];
	if (!rule || route.requestsPerDay < LOW_TRAFFIC_THRESHOLD) return null;
	return {
		pattern: route.pattern,
		kind,
		evidence: evidenceFor(route, mix),
		mode: rule.mode,
		actions: { ...rule.actions }
	};
}

/**
 * Merge accepted suggestions into a copy of `current` (never mutated).
 *
 * - The site-defaults suggestion (pattern '') overwrites default_actions for
 *   the groups it names.
 * - A route suggestion whose pattern already has a rule UPDATES that rule
 *   (suggested actions merged over the existing ones) — a pattern never
 *   appears twice.
 * - `modeChoice` is the user's explicit step-3 call:
 *     'keep'    → default_mode unchanged, NEW rules land in monitor, existing
 *                 rules keep their mode (the safe default).
 *     'enforce' → default_mode set to enforce and suggested rule modes apply.
 */
export function applySuggestions(
	current: PolicyDoc,
	suggestions: Suggestion[],
	modeChoice: 'keep' | 'enforce' = 'keep'
): PolicyDoc {
	const next = structuredClone(current);
	for (const s of suggestions) {
		if (s.kind === 'default') {
			for (const g of FAMILY_GROUPS) {
				const action = s.actions[g];
				if (action) next.default_actions[g] = action;
			}
			continue;
		}
		const existing = next.routes.find((r) => r.pattern === s.pattern);
		if (existing) {
			existing.actions = { ...existing.actions, ...s.actions };
			if (modeChoice === 'enforce') existing.mode = s.mode;
		} else {
			next.routes.push({
				pattern: s.pattern,
				mode: modeChoice === 'enforce' ? s.mode : 'monitor',
				actions: { ...s.actions }
			});
		}
	}
	if (modeChoice === 'enforce') next.default_mode = 'enforce';
	return next;
}

/**
 * The whole pipeline: classify the observed routes, build the suggestion list
 * (route rules by traffic rank, then the site-defaults row), and merge it
 * into a copy of the current policy with the safe 'keep' mode choice — the
 * returned policy never flips monitor → enforce.
 */
export function buildSuggestedPolicy(
	current: PolicyDoc,
	observed: ObservedRoute[],
	families: Family[],
	volumes: Partial<Record<FamilyGroup, number>>
): { policy: PolicyDoc; suggestions: Suggestion[] } {
	const ranked = [...observed].sort(
		(a, b) => b.requestsPerDay - a.requestsPerDay || a.pattern.localeCompare(b.pattern)
	);
	const suggestions: Suggestion[] = [];
	for (const route of ranked) {
		const s = suggestForRoute(route, deriveGroupMix(route.pattern, families, volumes));
		if (s) suggestions.push(s);
	}

	const covered = new Set(suggestions.map((s) => s.pattern));
	const fallback = ranked.filter((r) => !covered.has(r.pattern));
	const fallbackVolume = fallback.reduce((sum, r) => sum + r.requestsPerDay, 0);
	suggestions.push({
		pattern: '',
		kind: 'default',
		evidence:
			fallback.length > 0
				? t('wizard.baseline', { count: fallback.length, n: fmtNum(fallbackVolume) })
				: t('wizard.baselineAll'),
		mode: 'monitor',
		actions: { ...SUGGESTED_DEFAULTS }
	});

	return { policy: applySuggestions(current, suggestions, 'keep'), suggestions };
}
