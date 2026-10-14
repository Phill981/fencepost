import { describe, expect, it } from 'vitest';
import type { TimeRange } from '../types';
import {
	blockedRangeDays,
	confirmSummary,
	getBlockedView,
	perDay,
	sourceLabel,
	type BlockedFamily
} from './blocked';

const RANGES: TimeRange[] = ['1h', '24h', '7d', '30d'];

const gptbot = (over: Partial<BlockedFamily> = {}): BlockedFamily => ({
	id: 'openai:gptbot',
	operator: 'OpenAI',
	name: 'GPTBot',
	group: 'ai_training',
	source: 'route:/blog/*',
	action: 'block',
	blockedCount: 38_400,
	limitedCount: 0,
	lastSeen: '2026-10-14T11:57:00.000Z',
	...over
});

describe('blocked mock', () => {
	it('is deterministic — repeated calls return identical data', () => {
		expect(getBlockedView('24h')).toEqual(getBlockedView('24h'));
		expect(getBlockedView('7d')).toEqual(getBlockedView('7d'));
	});

	it('marks itself as demo data and echoes the range', () => {
		const view = getBlockedView('24h');
		expect(view.demo).toBe(true);
		expect(view.range).toBe('24h');
	});

	it('lists only families with block/limit activity, sorted descending', () => {
		for (const range of RANGES) {
			const { families } = getBlockedView(range);
			expect(families.length).toBeGreaterThan(0);
			const totals = families.map((f) => f.blockedCount + f.limitedCount);
			for (const t of totals) expect(t).toBeGreaterThan(0);
			expect([...totals].sort((a, b) => b - a)).toEqual(totals);
		}
	});

	it('volumes scale monotonically with the range', () => {
		const total = (range: TimeRange) =>
			getBlockedView(range).families.reduce((s, f) => s + f.blockedCount + f.limitedCount, 0);
		expect(total('1h')).toBeLessThan(total('24h'));
		expect(total('24h')).toBeLessThan(total('7d'));
		expect(total('7d')).toBeLessThan(total('30d'));
	});

	it('covers the expected families with full rows', () => {
		const view = getBlockedView('24h');
		const ids = view.families.map((f) => f.id);
		for (const id of ['openai:gptbot', 'anthropic:claudebot', 'spoofed:openai:gptbot']) {
			expect(ids).toContain(id);
		}
		for (const f of view.families) {
			expect(f.operator).toBeTruthy();
			expect(f.name).toBeTruthy();
			expect(['allow', 'limit', 'cache', 'tarpit', 'block']).toContain(f.action);
			expect(Date.parse(f.lastSeen)).not.toBeNaN();
		}
	});

	it('ships a non-empty allowlist with kind/value entries', () => {
		const { allowlist } = getBlockedView('24h');
		expect(allowlist.length).toBeGreaterThan(0);
		for (const e of allowlist) {
			expect(e.kind).toBeTruthy();
			expect(e.value).toBeTruthy();
		}
	});
});

describe('mapping logic', () => {
	it('range days mirror the house ranges', () => {
		expect(blockedRangeDays('1h')).toBeCloseTo(1 / 24);
		expect(blockedRangeDays('24h')).toBe(1);
		expect(blockedRangeDays('7d')).toBe(7);
		expect(blockedRangeDays('30d')).toBe(30);
	});

	it('perDay normalises counts to a daily rate', () => {
		const f = gptbot({ blockedCount: 700, limitedCount: 70 });
		expect(perDay(f, '7d')).toBe(110);
		expect(perDay(f, '24h')).toBe(770);
		expect(perDay(gptbot({ blockedCount: 10, limitedCount: 0 }), '1h')).toBe(240);
	});

	it('sourceLabel explains route rules, defaults and overrides in plain language', () => {
		expect(sourceLabel(gptbot())).toBe('Blocked by the /blog/* route rule');
		expect(sourceLabel(gptbot({ source: 'default', action: 'limit' }))).toBe(
			'Rate-limited by the site default for ai training'
		);
		expect(
			sourceLabel(gptbot({ source: 'default', action: 'block', group: 'unverified_automation' }))
		).toBe('Blocked by the site default for unverified automation');
		expect(sourceLabel(gptbot({ source: 'family_override', action: 'allow' }))).toBe(
			'Allowed by a site-wide override (set here)'
		);
	});

	it('confirmSummary spells out the one-click change', () => {
		expect(confirmSummary(gptbot(), 'allow', '24h')).toBe(
			'Allow openai:gptbot site-wide — overrides the /blog/* block rule, ~38,400 requests/day'
		);
		expect(
			confirmSummary(
				gptbot({ source: 'default', action: 'limit', limitedCount: 700 }),
				'block',
				'7d'
			)
		).toBe('Block openai:gptbot site-wide — overrides the limit site default, ~5,586 requests/day');
		expect(
			confirmSummary(gptbot({ source: 'family_override', action: 'allow' }), 'limit', '24h')
		).toBe(
			'Limit openai:gptbot site-wide — replaces the current allow override, ~38,400 requests/day'
		);
	});

	it('confirmSummary for clear says what applies again', () => {
		expect(
			confirmSummary(gptbot({ source: 'family_override', action: 'allow' }), 'clear', '24h')
		).toBe(
			'Clear the site-wide override on openai:gptbot — route rules and site defaults apply again, ~38,400 requests/day'
		);
	});
});
