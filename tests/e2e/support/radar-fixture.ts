/**
 * A Scraper Radar answer in the control plane's shape, built from the real
 * bots.json, for specs that must not reach the internet: GPTBot blocked,
 * ClaudeBot partly blocked, PerplexityBot allowed, everyone else unmentioned.
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { REPO } from './env';

interface Entry {
	id: string;
	operator: string;
	name: string;
	ua_tokens: string[];
	verify: string[];
	purpose?: string;
}

const catalog = JSON.parse(readFileSync(join(REPO, 'packages/bots/bots.json'), 'utf8')) as {
	version: string;
	families: Entry[];
	search_engines: Entry[];
};

const STATUS: Record<string, string> = {
	gptbot: 'blocked',
	claudebot: 'partial',
	perplexitybot: 'allowed'
};

function entry(e: Entry, purpose: string | null) {
	const slug = e.id.split(':').pop()!;
	return {
		id: e.id,
		slug,
		name: e.name,
		operator: e.operator,
		purpose,
		token: e.ua_tokens[0],
		verify: e.verify.filter((v) => v !== 'none'),
		status: STATUS[slug] ?? 'allowed',
		mentioned: slug in STATUS
	};
}

export function radarFixture(domain = 'example.com') {
	const families = catalog.families.map((f) => entry(f, f.purpose ?? null));
	return {
		domain,
		checked_at: '2026-10-20T10:00:00+00:00',
		catalog_version: catalog.version,
		cached: false,
		robots: { status: 'ok', url: `https://${domain}/robots.txt`, http_status: 200, groups: 4 },
		llms: { status: 'missing', url: `https://${domain}/llms.txt`, http_status: 404 },
		families,
		search_engines: catalog.search_engines.map((e) => entry(e, null)),
		summary: {
			allowed: 1,
			blocked: 1,
			partial: 1,
			not_mentioned: families.length - 3,
			wildcard: 'allowed',
			search_blocked: 0
		}
	};
}
