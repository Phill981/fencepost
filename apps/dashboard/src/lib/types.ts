/** Shared domain types for the Fencepost dashboard. */

export type TimeRange = '1h' | '24h' | '7d' | '30d';

export const TIME_RANGES: TimeRange[] = ['1h', '24h', '7d', '30d'];

/** What the SDK decided a request was. */
export type Verdict =
	'human' | 'verified_search' | 'verified_ai_crawler' | 'unverified_automation' | 'unknown';

export const VERDICTS: Verdict[] = [
	'human',
	'verified_search',
	'verified_ai_crawler',
	'unverified_automation',
	'unknown'
];

/** What a policy does with a request. */
export type Action = 'allow' | 'limit' | 'cache' | 'tarpit' | 'block';

export const ACTIONS: Action[] = ['allow', 'limit', 'cache', 'tarpit', 'block'];

/** The policy matrix rows: groups of bot families. */
export type FamilyGroup =
	'search_engine' | 'ai_training' | 'ai_search' | 'ai_agent' | 'unverified_automation' | 'unknown';

export const FAMILY_GROUPS: FamilyGroup[] = [
	'search_engine',
	'ai_training',
	'ai_search',
	'ai_agent',
	'unverified_automation',
	'unknown'
];

export const GROUP_LABELS: Record<FamilyGroup, string> = {
	search_engine: 'Search engines',
	ai_training: 'AI training',
	ai_search: 'AI search',
	ai_agent: 'AI agents',
	unverified_automation: 'Unverified automation',
	unknown: 'Unknown'
};

export type Purpose = 'training' | 'search' | 'agent';

export interface Site {
	id: string;
	name: string;
	domain: string;
}

/** One bot operator family (GPTBot, ClaudeBot, …). */
export interface Family {
	id: string;
	name: string;
	operator: string;
	purpose: Purpose;
	group: FamilyGroup;
	verified: boolean;
	docsUrl: string;
	requests: number;
	trend: number[];
	action: Action;
	firstSeen: string; // ISO timestamp
}

/** One bucket of the verdict time series. */
export interface UsagePoint {
	ts: string; // ISO timestamp (bucket start)
	counts: Record<Verdict, number>;
}

export interface OverviewStats {
	requests: number;
	automatedPct: number;
	blocked: number;
	costSavedUsd: number;
	deltas: { requests: number; automatedPct: number; blocked: number; costSavedUsd: number };
}

export interface Signal {
	name: string;
	value: string;
	weight: number; // -1..1 contribution to the automation score
}

/** One row in the Traffic table (sampled request). */
export interface TrafficEntry {
	id: string;
	ts: string;
	family: string;
	verdict: Verdict;
	route: string;
	asn: string;
	country: string;
	score: number; // 0..1 automation score
	action: Action;
	monitor: boolean; // true = policy was in monitor mode ("would have")
	sparkline: number[];
	signals: Signal[];
	policyFired: string; // human-readable description of the rule that matched
}

/** A route pattern discovered from observed traffic, offered when adding rules. */
export interface ObservedRoute {
	pattern: string;
	requestsPerDay: number;
	lastSeen: string;
}

/** A route rule inside the compiled policy. */
export interface RouteRule {
	pattern: string;
	mode: 'monitor' | 'enforce';
	actions: Partial<Record<FamilyGroup, Action>>;
}

export interface AllowlistEntry {
	kind: 'ua' | 'ip' | 'asn';
	value: string;
}

/** The compiled policy JSON shape shipped to SDKs. */
export interface PolicyDoc {
	site: string;
	version: number;
	default_mode: 'monitor' | 'enforce';
	default_actions: Record<FamilyGroup, Action>;
	routes: RouteRule[];
	allowlist: AllowlistEntry[];
}

export interface SdkStatus {
	heartbeat: 'ok' | 'stale' | 'never';
	lastSeen: string | null;
	sdkVersion: string | null;
	fastPathVersion: number | null;
	siteKey: string;
}

export type AlertKind = 'new_family' | 'spike' | 'block_rate_change';

export interface AlertRule {
	id: string;
	kind: AlertKind;
	label: string;
	threshold: string;
	enabled: boolean;
}

export interface AlertDestination {
	id: string;
	kind: 'slack' | 'email';
	target: string;
	enabled: boolean;
}

export interface AlertEvent {
	id: string;
	ts: string;
	kind: AlertKind;
	message: string;
	delivered: string[]; // destination labels
}

export interface Invoice {
	id: string;
	date: string;
	amountUsd: number;
	status: 'paid' | 'open';
}

export interface BillingInfo {
	plan: string;
	pricePerMonthUsd: number;
	includedRequests: number;
	usedRequests: number;
	spendCapUsd: number;
	trialDaysLeft: number;
	invoices: Invoice[];
	portalUrl: string;
}

export interface Member {
	id: string;
	name: string;
	email: string;
	role: 'owner' | 'admin' | 'viewer';
}

export interface ApiToken {
	id: string;
	label: string;
	prefix: string;
	createdAt: string;
	lastUsed: string | null;
}

export interface OrgSettings {
	orgName: string;
	dataRegion: 'eu-central' | 'us-east';
	retentionDays: 30 | 90 | 365;
}
