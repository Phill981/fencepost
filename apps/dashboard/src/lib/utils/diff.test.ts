import { describe, expect, it } from 'vitest';
import type { PolicyDoc } from '../types';
import { diffPolicy } from './diff';

function basePolicy(): PolicyDoc {
	return {
		site: 'site_test',
		version: 1,
		default_mode: 'monitor',
		default_actions: {
			search_engine: 'allow',
			ai_training: 'allow',
			ai_search: 'limit',
			ai_agent: 'allow',
			unverified_automation: 'limit',
			unknown: 'allow'
		},
		routes: [{ pattern: '/blog/*', mode: 'enforce', actions: { ai_training: 'block' } }],
		allowlist: [{ kind: 'ua', value: 'UptimeRobot/2.0' }]
	};
}

describe('policy diff summaries', () => {
	it('returns no lines for identical policies', () => {
		expect(diffPolicy(basePolicy(), basePolicy())).toEqual([]);
	});

	it('summarizes a default action change with volume', () => {
		const next = basePolicy();
		next.default_actions.ai_training = 'block';
		const lines = diffPolicy(basePolicy(), next, { ai_training: 41_000 });
		expect(lines).toHaveLength(1);
		expect(lines[0]).toBe(
			'Block AI training crawlers by default (was allow), ~41k requests/day affected.'
		);
	});

	it('omits the volume suffix when no volume is known', () => {
		const next = basePolicy();
		next.default_actions.unknown = 'tarpit';
		const lines = diffPolicy(basePolicy(), next);
		expect(lines).toEqual(['Tarpit unknown traffic by default (was allow).']);
	});

	it('summarizes the monitor → enforce switch in plain language', () => {
		const next = basePolicy();
		next.default_mode = 'enforce';
		expect(diffPolicy(basePolicy(), next)[0]).toContain('monitor to enforce');
	});

	it('summarizes an added route rule with its overrides', () => {
		const next = basePolicy();
		next.routes.push({ pattern: '/docs/*', mode: 'monitor', actions: { ai_search: 'cache' } });
		const lines = diffPolicy(basePolicy(), next);
		expect(lines).toEqual([
			'Add rule on /docs/* (monitor): serve cached copies to AI search crawlers.'
		]);
	});

	it('summarizes a removed route rule', () => {
		const next = basePolicy();
		next.routes = [];
		expect(diffPolicy(basePolicy(), next)).toEqual([
			'Remove the /blog/* rule — site defaults apply there again.'
		]);
	});

	it('summarizes per-route action changes with volume', () => {
		const next = basePolicy();
		next.routes[0].actions.ai_training = 'tarpit';
		const lines = diffPolicy(basePolicy(), next, { ai_training: 77_300 });
		expect(lines).toEqual([
			'Tarpit AI training crawlers on /blog/* (was block), ~77.3k requests/day affected.'
		]);
	});

	it('summarizes a per-route mode change', () => {
		const next = basePolicy();
		next.routes[0].mode = 'monitor';
		expect(diffPolicy(basePolicy(), next)).toEqual([
			'Set the /blog/* rule to monitor — actions are logged, not applied.'
		]);
	});

	it('summarizes allowlist additions and removals', () => {
		const next = basePolicy();
		next.allowlist = [{ kind: 'asn', value: 'AS13335' }];
		const lines = diffPolicy(basePolicy(), next);
		expect(lines).toContain('Always allow ASN "AS13335" (allowlist).');
		expect(lines).toContain('Stop allowlisting UA "UptimeRobot/2.0" — normal policy applies.');
	});

	it('reports multiple simultaneous changes as one line each', () => {
		const next = basePolicy();
		next.default_mode = 'enforce';
		next.default_actions.ai_training = 'block';
		next.routes = [];
		const lines = diffPolicy(basePolicy(), next, { ai_training: 41_000 });
		expect(lines).toHaveLength(3);
	});
	it('summarizes pay-per-crawl charge actions and prices', () => {
		const next = basePolicy();
		next.default_actions.ai_training = 'charge';
		next.charge = { default_price_usd: 0.002, fallback: 'block' };
		next.routes[0].actions.ai_search = 'charge';
		next.routes[0].prices = { ai_search: 0.01 };
		const lines = diffPolicy(basePolicy(), next);
		expect(lines).toContain(
			'Charge (pay-per-crawl, beta) AI training crawlers by default (was allow).'
		);
		expect(lines).toContain(
			'Set the pay-per-crawl default price to $0.002 per request (was none).'
		);
		expect(lines).toContain('Price AI search crawlers on /blog/* at $0.01 per request (was none).');
		const later = structuredClone(next);
		later.charge = { default_price_usd: 0.002, fallback: 'limit' };
		expect(diffPolicy(next, later)).toEqual([
			'Unverified traffic on charge rules: limit (was block).'
		]);
	});
});
