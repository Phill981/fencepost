import { describe, expect, it } from 'vitest';
import { FAMILIES } from './bots-data';
import {
	DEFAULT_ACTION,
	DIRECTORY,
	DIRECTORY_SLUGS,
	ROBOTS_ONLY_TOKENS,
	countByVerify,
	engineBySlug,
	familyBySlug,
	robotsSnippet,
	siblings,
	slugOf
} from './directory';

describe('bot directory', () => {
	it('has one page per catalog family with a unique, URL-safe slug', () => {
		expect(DIRECTORY).toHaveLength(FAMILIES.length);
		expect(new Set(DIRECTORY_SLUGS).size).toBe(FAMILIES.length);
		for (const slug of DIRECTORY_SLUGS) expect(slug).toMatch(/^[a-z0-9-]+$/);
		expect(slugOf('openai:gptbot')).toBe('gptbot');
	});

	it('finds a family by slug and carries the catalog ranges', () => {
		const gptbot = familyBySlug('gptbot');
		expect(gptbot?.operator).toBe('OpenAI');
		expect(gptbot?.ip_ranges.length).toBeGreaterThan(0);
		expect(familyBySlug('claudebot')?.ip_ranges).toEqual([]);
		expect(familyBySlug('chatgpt-user')?.wba_origins).toEqual(['https://chatgpt.com']);
		expect(familyBySlug('nope')).toBeUndefined();
	});

	it('lists siblings from the same operator only', () => {
		const sibs = siblings(familyBySlug('gptbot')!);
		expect(sibs.map((s) => s.id)).toEqual(['openai:chatgpt-user', 'openai:oai-searchbot']);
	});

	it('knows which slugs are also verified search engines', () => {
		expect(engineBySlug('bingbot')?.rdns_suffixes).toContain('.search.msn.com');
		expect(engineBySlug('gptbot')).toBeUndefined();
	});

	it('mirrors the shipped default policy and the robots-only tokens', () => {
		expect(DEFAULT_ACTION).toEqual({ training: 'block', search: 'limit', agent: 'allow' });
		for (const id of ROBOTS_ONLY_TOKENS) expect(familyBySlug(slugOf(id))).toBeDefined();
	});

	it('renders robots.txt lines per user-agent token', () => {
		expect(robotsSnippet({ ua_tokens: ['GPTBot'] })).toBe('User-agent: GPTBot\nDisallow: /');
	});

	it('counts verification methods over the whole catalog', () => {
		const c = countByVerify();
		expect(c.ip + c.rdns + c.wba).toBeGreaterThan(0);
		expect(c.none).toBeGreaterThan(0);
		expect(FAMILIES.filter((f) => f.verify.every((v) => v === 'none'))).toHaveLength(c.none);
	});
});
