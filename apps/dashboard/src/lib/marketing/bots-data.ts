/**
 * Typed view over packages/bots/bots.json — the real, versioned operator
 * table — imported at build time so the marketing pages never invent a bot.
 */
import raw from '../../../../../packages/bots/bots.json';

export type Purpose = 'training' | 'search' | 'agent';

export interface BotFamily {
	id: string;
	operator: string;
	name: string;
	ua_tokens: string[];
	purpose: Purpose;
	verify: string[];
	ip_ranges_url: string | null;
	doc_url: string | null;
}

export interface SearchEngine {
	id: string;
	operator: string;
	name: string;
	ua_tokens: string[];
	verify: string[];
	doc_url: string | null;
}

export interface RawTool {
	id: string;
	name: string;
	ua_tokens: string[];
}

export const BOTS_VERSION: string = raw.version;
export const FAMILIES = raw.families as BotFamily[];
export const SEARCH_ENGINES = raw.search_engines as SearchEngine[];
export const RAW_TOOLS = raw.raw_tools as RawTool[];

/** What each purpose means for the person who owns the site. */
export const PURPOSE_INFO: Record<Purpose, { label: string; explain: string }> = {
	training: {
		label: 'training',
		explain:
			'Collects your pages to train foundation models. Blocking it has no effect on your search ranking or your traffic — the model simply trains without your content.'
	},
	search: {
		label: 'search',
		explain:
			'Fetches pages to answer user questions, usually with a citation. Blocking it removes you from those answers; allowing it can send you readers.'
	},
	agent: {
		label: 'agent',
		explain:
			'Acts for one user or script at request time — browsing assistants, scrapers, HTTP libraries. Volume is low per user but adds up, and intent varies.'
	}
};

/** How a family's identity can be checked, in plain language. */
export const VERIFY_INFO: Record<string, string> = {
	rdns: 'reverse DNS',
	ip: 'published IP ranges',
	wba: 'Web Bot Auth signature',
	none: 'user-agent string only (spoofable)'
};

export function verifySummary(verify: string[]): string {
	const real = verify.filter((v) => v !== 'none');
	if (real.length === 0) return VERIFY_INFO.none;
	return real.map((v) => VERIFY_INFO[v] ?? v).join(' + ');
}

/** Families grouped by operator, operators sorted alphabetically. */
export function familiesByOperator(families: BotFamily[]): Array<[string, BotFamily[]]> {
	const map = new Map<string, BotFamily[]>();
	for (const f of families) {
		const list = map.get(f.operator) ?? [];
		list.push(f);
		map.set(f.operator, list);
	}
	return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
}
