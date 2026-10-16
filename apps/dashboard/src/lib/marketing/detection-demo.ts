/**
 * "What would happen to this request" — the landing page's walk through the
 * detection stack. Client-side only, no API call: every weight below is the
 * documented seed weight from /docs/detection (services/decide/internal/score),
 * every family comes from the real operator table, and the sample policy is
 * the shipped default (search engines allowed, AI training blocked on /blog,
 * unverified automation limited). Illustration, never a live decision.
 */
import type { MessageKey } from '$lib/i18n';
import { FAMILIES, SEARCH_ENGINES, RAW_TOOLS } from './bots-data';

export type LayerId = 'identity' | 'network' | 'behaviour' | 'late' | 'reputation';
export const LAYERS: readonly LayerId[] = [
	'identity',
	'network',
	'behaviour',
	'late',
	'reputation'
];

export type Verdict = 'allow' | 'limit' | 'block';
export type Band = 'human' | 'unsure' | 'likely' | 'confirmed';

export interface Evidence {
	/** Signal label (message key) and the documented weight it adds. */
	label: MessageKey;
	weight: number;
}

export type PresetId =
	'gptbot' | 'spoofed' | 'googlebot' | 'wba' | 'requests' | 'headless' | 'reputation' | 'human';

export interface Preset {
	id: PresetId;
	/** Request facts shown in the "request" card. */
	ua: string;
	ip: string;
	/** Message key for the IP / headers remark (e.g. "inside OpenAI's published ranges"). */
	ipNote: MessageKey;
	route: string;
	/** Evidence per layer; a missing layer is "not run" (identity declared) or neutral. */
	evidence: Partial<Record<LayerId, Evidence[]>>;
	/** Why layers 4–5 did not run: a declared identity answered, or the score
	 *  after layers 1–3 was already at or above 60. `null` = they ran. */
	lateSkip: 'identity' | 'score' | null;
	/** Family label as the decision API would return it. */
	family: string;
	verified: boolean;
	/** Policy group the score and family map to. */
	group:
		'search_engine' | 'ai_training' | 'ai_search' | 'ai_agent' | 'unverified' | 'unknown' | 'human';
}

const name = (id: string) =>
	FAMILIES.find((f) => f.id === id)?.name ??
	SEARCH_ENGINES.find((s) => s.id === id)?.name ??
	RAW_TOOLS.find((r) => r.id === id)?.name ??
	id;

const first = (xs: string[]) => xs[0];
const gptbot = FAMILIES.find((f) => f.id === 'openai:gptbot');
const chatgptUser = FAMILIES.find((f) => f.id === 'openai:chatgpt-user');
const pyRequests = RAW_TOOLS.find((r) => r.id === 'raw:python-requests');

/** A real address from the operator's published ranges, so "inside" is true. */
const gptbotIp = (() => {
	const cidr = (gptbot as { ip_ranges?: string[] } | undefined)?.ip_ranges?.[0];
	return cidr ? cidr.split('/')[0].replace(/\.0$/, '.17') : '20.171.206.17';
})();

export const PRESETS: Preset[] = [
	{
		id: 'gptbot',
		ua: `${first(gptbot?.ua_tokens ?? ['GPTBot'])}/1.2`,
		ip: gptbotIp,
		ipNote: 'home.demo.ip.inside',
		route: '/blog/how-we-ship',
		evidence: { identity: [{ label: 'home.demo.sig.verifiedIp', weight: 90 }] },
		lateSkip: 'identity',
		family: 'openai:gptbot',
		verified: true,
		group: 'ai_training'
	},
	{
		id: 'spoofed',
		ua: `${first(gptbot?.ua_tokens ?? ['GPTBot'])}/1.2`,
		ip: '95.216.14.9',
		ipNote: 'home.demo.ip.outside',
		route: '/blog/how-we-ship',
		evidence: { identity: [{ label: 'home.demo.sig.impersonator', weight: 95 }] },
		lateSkip: 'identity',
		family: 'spoofed:gptbot',
		verified: false,
		group: 'unverified'
	},
	{
		id: 'googlebot',
		ua: 'Googlebot/2.1',
		ip: '66.249.66.1',
		ipNote: 'home.demo.ip.rdns',
		route: '/sitemap.xml',
		evidence: { identity: [{ label: 'home.demo.sig.verifiedRdns', weight: 90 }] },
		lateSkip: 'identity',
		family: 'google:googlebot',
		verified: true,
		group: 'search_engine'
	},
	{
		id: 'wba',
		ua: `${first(chatgptUser?.ua_tokens ?? ['ChatGPT-User'])}/1.0`,
		ip: '172.59.8.44',
		ipNote: 'home.demo.ip.wba',
		route: '/docs/quickstart',
		evidence: { identity: [{ label: 'home.demo.sig.wba', weight: 90 }] },
		lateSkip: 'identity',
		family: 'openai:chatgpt-user',
		verified: true,
		group: 'ai_agent'
	},
	{
		id: 'requests',
		ua: `${first(pyRequests?.ua_tokens ?? ['python-requests'])}/2.32`,
		ip: '3.120.77.201',
		ipNote: 'home.demo.ip.datacenter',
		route: '/api/search?q=*',
		evidence: {
			network: [
				{ label: 'home.demo.sig.rawTool', weight: 50 },
				{ label: 'home.demo.sig.datacenter', weight: 25 },
				{ label: 'home.demo.sig.noLang', weight: 10 }
			],
			behaviour: [{ label: 'home.demo.sig.rate120', weight: 20 }]
		},
		lateSkip: 'score',
		family: 'raw:python-requests',
		verified: false,
		group: 'unverified'
	},
	{
		id: 'headless',
		ua: 'Mozilla/5.0 … Chrome/130',
		ip: '45.33.98.12',
		ipNote: 'home.demo.ip.datacenter',
		route: '/products/412',
		evidence: {
			network: [{ label: 'home.demo.sig.datacenter', weight: 25 }],
			behaviour: [
				{ label: 'home.demo.sig.assets', weight: 15 },
				{ label: 'home.demo.sig.timing', weight: 15 }
			],
			late: [
				{ label: 'home.demo.sig.ja4Rotation', weight: 25 },
				{ label: 'home.demo.sig.h2Library', weight: 35 }
			]
		},
		lateSkip: null,
		family: 'unknown',
		verified: false,
		group: 'unverified'
	},
	{
		id: 'reputation',
		ua: 'Mozilla/5.0 (compatible; …)',
		ip: '185.220.101.3',
		ipNote: 'home.demo.ip.datacenter',
		route: '/catalog?page=14',
		evidence: {
			network: [
				{ label: 'home.demo.sig.datacenter', weight: 25 },
				{ label: 'home.demo.sig.noLang', weight: 10 }
			],
			behaviour: [{ label: 'home.demo.sig.timing', weight: 15 }],
			reputation: [{ label: 'home.demo.sig.rep70', weight: 20 }]
		},
		lateSkip: null,
		family: 'unknown',
		verified: false,
		group: 'unverified'
	},
	{
		id: 'human',
		ua: 'Mozilla/5.0 … Safari/605',
		ip: '84.112.4.77',
		ipNote: 'home.demo.ip.residential',
		route: '/pricing',
		evidence: { late: [{ label: 'home.demo.sig.h2Match', weight: -5 }] },
		lateSkip: null,
		family: 'unknown',
		verified: false,
		group: 'human'
	}
];

export function score(p: Preset): number {
	let s = 0;
	for (const layer of LAYERS) for (const e of p.evidence[layer] ?? []) s += e.weight;
	return Math.max(0, Math.min(100, s));
}

/** Score bands as documented: 0–20 human · 20–60 unsure · 60–85 likely · 85–100 confirmed. */
export function band(s: number): Band {
	if (s < 20) return 'human';
	if (s < 60) return 'unsure';
	if (s < 85) return 'likely';
	return 'confirmed';
}

/** The sample site policy: the shipped default matrix plus one route rule. */
export const SAMPLE_RULE = { pattern: '/blog/*', group: 'ai_training', action: 'block' } as const;

export function verdict(p: Preset): { action: Verdict; reason: MessageKey; status: number } {
	switch (p.group) {
		case 'search_engine':
			return { action: 'allow', reason: 'home.demo.reason.search', status: 200 };
		case 'ai_training':
			return p.route.startsWith('/blog/')
				? { action: 'block', reason: 'home.demo.reason.rule', status: 403 }
				: { action: 'allow', reason: 'home.demo.reason.default', status: 200 };
		case 'ai_search':
		case 'ai_agent':
			return { action: 'allow', reason: 'home.demo.reason.default', status: 200 };
		case 'unverified':
			return p.family.startsWith('spoofed:')
				? { action: 'block', reason: 'home.demo.reason.spoofed', status: 403 }
				: { action: 'limit', reason: 'home.demo.reason.unverified', status: 429 };
		default:
			return { action: 'allow', reason: 'home.demo.reason.human', status: 200 };
	}
}

/** Display name of the family as the dashboard shows it. */
export function familyLabel(p: Preset): string {
	if (p.family.startsWith('spoofed:')) return `spoofed:${name('openai:gptbot')}`;
	if (p.family === 'unknown') return 'unknown';
	return name(p.family);
}

/** Score after layers 1–3 only — what decides whether the late layers run. */
export function earlyScore(p: Preset): number {
	let s = 0;
	for (const layer of ['identity', 'network', 'behaviour'] as const)
		for (const e of p.evidence[layer] ?? []) s += e.weight;
	return Math.max(0, Math.min(100, s));
}
