/**
 * The public bot directory (/bots/<slug>): one prerendered page per catalog
 * family, built from packages/bots/bots.json. Everything shown comes from the
 * catalog or from the shipped default policy; nothing is invented per bot.
 */
import raw from '../../../../../packages/bots/bots.json';
import { FAMILIES, SEARCH_ENGINES, type BotFamily, type Purpose } from './bots-data';

/** The catalog's optional per-family fields the directory also shows. */
export interface FamilyDetail extends BotFamily {
	ip_ranges: string[];
	wba_origins?: string[];
}

export interface EngineDetail {
	id: string;
	operator: string;
	name: string;
	ua_tokens: string[];
	verify: string[];
	ip_ranges: string[];
	rdns_suffixes: string[];
	doc_url: string | null;
}

/** `openai:gptbot` → `gptbot`: the control plane's catalog id, URL-safe. */
export function slugOf(id: string): string {
	return id.split(':').pop() ?? id;
}

const RAW_FAMILIES = raw.families as FamilyDetail[];
const RAW_ENGINES = raw.search_engines as EngineDetail[];

/** Every directory page, in catalog order. */
export const DIRECTORY: FamilyDetail[] = FAMILIES.map((f) => {
	const full = RAW_FAMILIES.find((r) => r.id === f.id);
	return { ...f, ip_ranges: full?.ip_ranges ?? [], wba_origins: full?.wba_origins };
});

export function familyBySlug(slug: string): FamilyDetail | undefined {
	return DIRECTORY.find((f) => slugOf(f.id) === slug);
}

/** Other families of the same operator (for the "also from" row). */
export function siblings(family: FamilyDetail): FamilyDetail[] {
	return DIRECTORY.filter((f) => f.operator === family.operator && f.id !== family.id);
}

/** The slug is also a search engine (Bingbot, Applebot): its rDNS suffixes apply. */
export function engineBySlug(slug: string): EngineDetail | undefined {
	return RAW_ENGINES.find((e) => slugOf(e.id) === slug);
}

export const DIRECTORY_SLUGS: string[] = DIRECTORY.map((f) => slugOf(f.id));

/**
 * The shipped default action per purpose (apps/control …/policy_compiler.py
 * BASELINE_DEFAULT_ACTIONS). Verified search engines are always allowed.
 */
export const DEFAULT_ACTION: Record<Purpose, 'allow' | 'limit' | 'block'> = {
	training: 'block',
	search: 'limit',
	agent: 'allow'
};

/**
 * Tokens that exist only in robots.txt: no fetcher ever sends them, the
 * traffic arrives under the operator's other user-agents (packages/bots README).
 */
export const ROBOTS_ONLY_TOKENS = new Set(['google:google-extended', 'apple:applebot-extended']);

/** The robots.txt lines that ask this family to stay away (a request, not enforcement). */
export function robotsSnippet(family: { ua_tokens: string[] }): string {
	return family.ua_tokens.map((tok) => `User-agent: ${tok}\nDisallow: /`).join('\n\n');
}

/** Families that share the given verification method. */
export function countByVerify(families: BotFamily[] = FAMILIES): Record<string, number> {
	const out: Record<string, number> = { ip: 0, rdns: 0, wba: 0, none: 0 };
	for (const f of families) {
		const real = f.verify.filter((v) => v !== 'none');
		if (real.length === 0) out.none += 1;
		for (const v of real) out[v] = (out[v] ?? 0) + 1;
	}
	return out;
}

export { SEARCH_ENGINES };
