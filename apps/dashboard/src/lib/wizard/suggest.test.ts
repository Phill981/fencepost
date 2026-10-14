import { describe, expect, it } from 'vitest';
import type { Family, FamilyGroup, ObservedRoute, PolicyDoc } from '../types';
import {
	applySuggestions,
	buildSuggestedPolicy,
	classifyRoute,
	deriveGroupMix,
	LOW_TRAFFIC_THRESHOLD,
	mixSummary,
	SUGGESTED_DEFAULTS,
	suggestForRoute
} from './suggest';

function basePolicy(): PolicyDoc {
	return {
		site: 'site_test',
		version: 3,
		default_mode: 'monitor',
		default_actions: {
			search_engine: 'allow',
			ai_training: 'allow',
			ai_search: 'allow',
			ai_agent: 'allow',
			unverified_automation: 'allow',
			unknown: 'allow'
		},
		routes: [{ pattern: '/blog/*', mode: 'enforce', actions: { ai_agent: 'tarpit' } }],
		allowlist: []
	};
}

function fam(id: string, group: FamilyGroup, requests: number): Family {
	return {
		id,
		name: id,
		operator: 'Test',
		purpose: 'training',
		group,
		verified: true,
		verifiedPct: 100,
		docsUrl: 'https://example.com',
		requests,
		trend: [],
		action: 'allow',
		firstSeen: '2026-01-01T00:00:00.000Z'
	};
}

const FAMILIES: Family[] = [
	fam('gptbot', 'ai_training', 30_000),
	fam('claude-search', 'ai_search', 9_000),
	fam('googlebot', 'search_engine', 12_000),
	fam('operator', 'ai_agent', 4_000),
	fam('scraper', 'unverified_automation', 8_000)
];

const VOLUMES: Partial<Record<FamilyGroup, number>> = {
	search_engine: 12_000,
	ai_training: 30_000,
	ai_search: 9_000,
	ai_agent: 4_000,
	unverified_automation: 8_000,
	unknown: 2_000
};

function route(pattern: string, requestsPerDay = 10_000): ObservedRoute {
	return { pattern, requestsPerDay, lastSeen: '2026-10-14T12:00:00.000Z' };
}

describe('classifyRoute', () => {
	it('classifies content prefixes as content', () => {
		expect(classifyRoute('/blog/*')).toBe('content');
		expect(classifyRoute('/docs/*')).toBe('content');
		expect(classifyRoute('/changelog/*')).toBe('content');
		expect(classifyRoute('/customers/*')).toBe('content');
	});

	it('classifies api paths as api', () => {
		expect(classifyRoute('/api/public/*')).toBe('api');
		expect(classifyRoute('/api/v2/search')).toBe('api');
		expect(classifyRoute('/graphql')).toBe('api');
	});

	it('classifies crawler plumbing and static prefixes as asset', () => {
		expect(classifyRoute('/sitemap.xml')).toBe('asset');
		expect(classifyRoute('sitemap-posts.xml')).toBe('asset');
		expect(classifyRoute('/robots.txt')).toBe('asset');
		expect(classifyRoute('/feed.xml')).toBe('asset');
		expect(classifyRoute('/static/*')).toBe('asset');
	});

	it('classifies everything else as other', () => {
		expect(classifyRoute('/')).toBe('other');
		expect(classifyRoute('/pricing')).toBe('other');
		expect(classifyRoute('/signup')).toBe('other');
	});
});

describe('deriveGroupMix', () => {
	it('is a normalized share map', () => {
		const mix = deriveGroupMix('/blog/*', FAMILIES, VOLUMES);
		const total = Object.values(mix).reduce((s, v) => s + v, 0);
		expect(total).toBeCloseTo(1, 10);
	});

	it('skews content routes toward AI training and api routes toward agents', () => {
		const content = deriveGroupMix('/blog/*', FAMILIES, VOLUMES);
		const api = deriveGroupMix('/api/public/*', FAMILIES, VOLUMES);
		expect(content.ai_training).toBeGreaterThan(api.ai_training);
		expect(api.ai_agent).toBeGreaterThan(content.ai_agent);
	});

	it('falls back to family request sums when volumes are missing', () => {
		const mix = deriveGroupMix('/blog/*', FAMILIES, {});
		expect(mix.ai_training).toBeGreaterThan(0);
		const total = Object.values(mix).reduce((s, v) => s + v, 0);
		expect(total).toBeCloseTo(1, 10);
	});

	it('is uniform-ish (never NaN) with no families and no volumes', () => {
		const mix = deriveGroupMix('/pricing', [], {});
		const total = Object.values(mix).reduce((s, v) => s + v, 0);
		expect(total).toBeCloseTo(1, 10);
		for (const v of Object.values(mix)) expect(Number.isNaN(v)).toBe(false);
	});
});

describe('suggestForRoute', () => {
	const mix = deriveGroupMix('/blog/*', FAMILIES, VOLUMES);

	it('suggests block/cache/limit as an enforce rule for content routes', () => {
		const s = suggestForRoute(route('/blog/*', 41_000), mix);
		expect(s).not.toBeNull();
		expect(s!.kind).toBe('content');
		expect(s!.mode).toBe('enforce');
		expect(s!.actions).toEqual({
			ai_training: 'block',
			ai_search: 'cache',
			unverified_automation: 'limit'
		});
	});

	it('suggests limit/allow as an enforce rule for api routes', () => {
		const s = suggestForRoute(
			route('/api/public/*'),
			deriveGroupMix('/api/public/*', FAMILIES, VOLUMES)
		);
		expect(s).not.toBeNull();
		expect(s!.kind).toBe('api');
		expect(s!.mode).toBe('enforce');
		expect(s!.actions).toEqual({ unverified_automation: 'limit', ai_agent: 'allow' });
	});

	it('leaves asset and other routes to the site defaults', () => {
		expect(suggestForRoute(route('/sitemap.xml'), mix)).toBeNull();
		expect(suggestForRoute(route('/pricing'), mix)).toBeNull();
	});

	it('leaves low-traffic routes to the site defaults', () => {
		expect(suggestForRoute(route('/blog/*', LOW_TRAFFIC_THRESHOLD - 1), mix)).toBeNull();
		expect(suggestForRoute(route('/blog/*', LOW_TRAFFIC_THRESHOLD), mix)).not.toBeNull();
	});

	it('writes an evidence line with volume and the top group share', () => {
		const s = suggestForRoute(route('/blog/*', 41_000), mix)!;
		expect(s.evidence).toMatch(/^~41k req\/day, \d+% /);
		const topPct = mixSummary(mix)[0].pct;
		expect(s.evidence).toContain(`${topPct}%`);
	});
});

describe('buildSuggestedPolicy', () => {
	const observed = [
		route('/blog/*', 41_000),
		route('/docs/*', 21_000),
		route('/api/public/*', 14_000),
		route('/pricing', 9_000),
		route('/sitemap.xml', 4_000),
		route('/drafts/*', 100)
	];

	it('suggests rules for content and api routes plus one site-defaults row', () => {
		const { suggestions } = buildSuggestedPolicy(basePolicy(), observed, FAMILIES, VOLUMES);
		expect(suggestions.map((s) => s.pattern)).toEqual(['/blog/*', '/docs/*', '/api/public/*', '']);
		expect(suggestions.at(-1)!.kind).toBe('default');
		expect(suggestions.at(-1)!.actions).toEqual(SUGGESTED_DEFAULTS);
	});

	it('never duplicates an existing pattern — it updates that rule instead', () => {
		const { policy } = buildSuggestedPolicy(basePolicy(), observed, FAMILIES, VOLUMES);
		const blogRules = policy.routes.filter((r) => r.pattern === '/blog/*');
		expect(blogRules).toHaveLength(1);
		// merged: the suggested actions land on top of the existing override
		expect(blogRules[0].actions).toEqual({
			ai_agent: 'tarpit',
			ai_training: 'block',
			ai_search: 'cache',
			unverified_automation: 'limit'
		});
	});

	it('applies the suggested default matrix and keeps default_mode monitor', () => {
		const { policy } = buildSuggestedPolicy(basePolicy(), observed, FAMILIES, VOLUMES);
		expect(policy.default_actions).toEqual(SUGGESTED_DEFAULTS);
		expect(policy.default_mode).toBe('monitor');
	});

	it('keeps new rules in monitor and existing rule modes untouched by default', () => {
		const { policy } = buildSuggestedPolicy(basePolicy(), observed, FAMILIES, VOLUMES);
		expect(policy.routes.find((r) => r.pattern === '/docs/*')!.mode).toBe('monitor');
		expect(policy.routes.find((r) => r.pattern === '/blog/*')!.mode).toBe('enforce');
	});

	it('is deterministic', () => {
		const a = buildSuggestedPolicy(basePolicy(), observed, FAMILIES, VOLUMES);
		const b = buildSuggestedPolicy(basePolicy(), observed, FAMILIES, VOLUMES);
		expect(a).toEqual(b);
	});

	it('does not mutate the current policy', () => {
		const current = basePolicy();
		buildSuggestedPolicy(current, observed, FAMILIES, VOLUMES);
		expect(current).toEqual(basePolicy());
	});

	it('handles empty inputs: only the site-defaults suggestion remains', () => {
		const { policy, suggestions } = buildSuggestedPolicy(basePolicy(), [], [], {});
		expect(suggestions).toHaveLength(1);
		expect(suggestions[0].kind).toBe('default');
		expect(policy.routes).toEqual(basePolicy().routes);
		expect(policy.default_actions).toEqual(SUGGESTED_DEFAULTS);
	});
});

describe('applySuggestions', () => {
	const { suggestions } = buildSuggestedPolicy(
		basePolicy(),
		[route('/blog/*', 41_000), route('/docs/*', 21_000)],
		FAMILIES,
		VOLUMES
	);

	it("'enforce' opts the site into enforce mode and suggested rule modes", () => {
		const next = applySuggestions(basePolicy(), suggestions, 'enforce');
		expect(next.default_mode).toBe('enforce');
		expect(next.routes.find((r) => r.pattern === '/docs/*')!.mode).toBe('enforce');
	});

	it('applies only the suggestions it is given (removed rows stay out)', () => {
		const kept = suggestions.filter((s) => s.pattern !== '/docs/*');
		const next = applySuggestions(basePolicy(), kept, 'keep');
		expect(next.routes.some((r) => r.pattern === '/docs/*')).toBe(false);
		expect(next.routes.some((r) => r.pattern === '/blog/*')).toBe(true);
	});

	it('bumps nothing and keeps version/site untouched', () => {
		const next = applySuggestions(basePolicy(), suggestions, 'keep');
		expect(next.version).toBe(3);
		expect(next.site).toBe('site_test');
	});
});
