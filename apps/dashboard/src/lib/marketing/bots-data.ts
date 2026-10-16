/**
 * Typed view over packages/bots/bots.json — the real, versioned operator
 * table — imported at build time so the marketing pages never invent a bot.
 */
import raw from '../../../../../packages/bots/bots.json';
import { labelMap, t } from '$lib/i18n/translate';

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
const purposeInfo = (p: Purpose) => ({
	get label() {
		return t(`crawl.purpose.${p}`);
	},
	get explain() {
		return t(`crawl.explain.${p}`);
	}
});

export const PURPOSE_INFO: Record<Purpose, { readonly label: string; readonly explain: string }> = {
	training: purposeInfo('training'),
	search: purposeInfo('search'),
	agent: purposeInfo('agent')
};

/** How a family's identity can be checked, in plain language. */
export const VERIFY_INFO: Record<string, string> = labelMap({
	rdns: 'crawl.verify.rdns',
	ip: 'crawl.verify.ip',
	wba: 'crawl.verify.wba',
	none: 'crawl.verify.none'
});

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
