import { describe, expect, it } from 'vitest';
import type { TimeRange } from '../types';
import {
	blockedSentence,
	familyColors,
	freshnessLabel,
	getVisibilityView,
	REFERRALS_NOTE,
	sourceShort,
	topSearchFamilies,
	visibilityApi,
	visibilityTotals,
	type VisibilityView
} from './visibility';

const RANGES: TimeRange[] = ['1h', '24h', '7d', '30d'];
const BUCKETS: Record<TimeRange, number> = { '1h': 12, '24h': 24, '7d': 28, '30d': 30 };

describe('visibility mock', () => {
	it('is deterministic — repeated calls return identical data', () => {
		expect(getVisibilityView('24h')).toEqual(getVisibilityView('24h'));
		expect(getVisibilityView('30d')).toEqual(getVisibilityView('30d'));
	});

	it('is flagged demo, echoes the range and aligns trends to buckets', () => {
		for (const range of RANGES) {
			const view = getVisibilityView(range);
			expect(view.demo).toBe(true);
			expect(view.range).toBe(range);
			expect(view.buckets).toHaveLength(BUCKETS[range]);
			for (const f of view.families) expect(f.trend).toHaveLength(BUCKETS[range]);
		}
	});

	it('lists AI families first, search engines after for context', () => {
		const purposes = getVisibilityView('24h').families.map((f) => f.purpose);
		const firstEngine = purposes.indexOf('search_engine');
		expect(firstEngine).toBeGreaterThan(0);
		expect(purposes.slice(firstEngine).every((p) => p === 'search_engine')).toBe(true);
	});

	it('routes carry only AI crawlers, and freshness ignores agent-only reads', () => {
		const view = getVisibilityView('24h');
		const engines = new Set(
			view.families.filter((f) => f.purpose === 'search_engine').map((f) => f.id)
		);
		for (const r of view.routes) {
			expect(r.crawlers.every((c) => !engines.has(c.id))).toBe(true);
			const searchHours = r.crawlers
				.filter((c) => view.families.find((f) => f.id === c.id)?.purpose === 'ai_search')
				.map((c) => c.hoursSince ?? Infinity);
			expect(r.freshestHours).toBe(searchHours.length ? Math.min(...searchHours) : null);
		}
	});

	it('blocked-but-valuable lists the rate-limited AI search crawlers, busiest first', () => {
		const list = getVisibilityView('24h').blockedButValuable;
		expect(list.map((b) => b.id)[0]).toBe('openai:oai-searchbot');
		expect(list.every((b) => b.purpose === 'ai_search' && b.action === 'limit')).toBe(true);
		const perDay = list.map((b) => b.requestsPerDay);
		expect(perDay).toEqual([...perDay].sort((a, b) => b - a));
	});

	it('demo referrals are each flagged demo', () => {
		const referrals = getVisibilityView('7d').referrals;
		expect(referrals).not.toBeNull();
		expect(referrals!.map((r) => r.host)).toContain('chatgpt.com');
		expect(referrals!.every((r) => r.demo === true)).toBe(true);
	});

	it('falls back to the mock when no control plane is configured', async () => {
		expect(await visibilityApi.view('24h')).toEqual(getVisibilityView('24h'));
	});
});

describe('visibility helpers', () => {
	const live: VisibilityView = {
		range: '24h',
		families: [
			{
				id: 'openai:oai-searchbot',
				operator: 'OpenAI',
				name: 'OAI-SearchBot',
				purpose: 'ai_search',
				requests: 2400,
				routes: 12,
				verifiedPct: 97,
				lastSeen: '2026-10-14T11:00:00Z',
				trend: [],
				action: 'limit',
				source: 'default'
			},
			{
				id: 'openai:chatgpt-user',
				operator: 'OpenAI',
				name: 'ChatGPT-User',
				purpose: 'ai_agent',
				requests: 600,
				routes: 5,
				verifiedPct: 92,
				lastSeen: '2026-10-14T11:30:00Z',
				trend: [],
				action: 'allow',
				source: 'default'
			},
			{
				id: 'google:googlebot',
				operator: 'Google',
				name: 'Googlebot',
				purpose: 'search_engine',
				requests: 9000,
				routes: 40,
				verifiedPct: 99,
				lastSeen: '2026-10-14T11:59:00Z',
				trend: [],
				action: 'allow',
				source: 'default'
			}
		],
		routes: [
			{ route: '/docs/*', requests: 10, crawlers: [], freshestHours: 3 },
			{ route: '/pricing', requests: 2, crawlers: [], freshestHours: null }
		],
		blockedButValuable: [],
		referrals: null,
		referralsNote: REFERRALS_NOTE
	};

	it('derives totals when the payload omits them (search engines excluded)', () => {
		expect(visibilityTotals(live)).toEqual({
			aiSearchRequests: 2400,
			aiAgentRequests: 600,
			crawlersSeen: 2,
			routesIndexed: 1
		});
	});

	it('top search families exclude agents and engines, capped at n', () => {
		expect(topSearchFamilies(live).map((f) => f.id)).toEqual(['openai:oai-searchbot']);
		expect(topSearchFamilies(getVisibilityView('24h'), 3)).toHaveLength(3);
	});

	it('colors follow the entity, not the rank, and never repeat within a set', () => {
		const a = familyColors(['perplexity:perplexitybot', 'openai:oai-searchbot']);
		const b = familyColors(['openai:oai-searchbot', 'perplexity:perplexitybot']);
		expect(a).toEqual(b);
		const mixed = familyColors(['x:one', 'openai:oai-searchbot', 'x:two', 'x:three']);
		expect(new Set(Object.values(mixed)).size).toBe(4);
		expect(mixed['openai:oai-searchbot']).toBe('var(--cat-3)');
	});

	it('formats freshness', () => {
		expect(freshnessLabel(null)).toBe('—');
		expect(freshnessLabel(0.4)).toBe('<1h');
		expect(freshnessLabel(3.2)).toBe('3h');
		expect(freshnessLabel(72)).toBe('3d');
	});

	it('writes the blocked-but-valuable sentence', () => {
		expect(
			blockedSentence({
				id: 'perplexity:perplexitybot',
				name: 'PerplexityBot',
				operator: 'Perplexity',
				purpose: 'ai_search',
				action: 'block',
				source: 'family_override',
				requestsPerDay: 1234
			})
		).toBe(
			'Your policy blocks PerplexityBot, which feeds Perplexity answers — ~1.2k fetches/day you are not getting cited for.'
		);
		expect(
			blockedSentence({
				id: 'anthropic:claude-user',
				action: 'limit',
				source: 'default',
				purpose: 'ai_agent',
				operator: 'Anthropic',
				requestsPerDay: 0
			})
		).toBe(
			'Your policy rate-limits anthropic:claude-user, which fetches pages live for Claude users — no fetches in this range, so nothing of yours can be cited.'
		);
		expect(sourceShort('route:/blog/*')).toBe('rule /blog/*');
		expect(sourceShort('family_override')).toBe('override');
	});
});
