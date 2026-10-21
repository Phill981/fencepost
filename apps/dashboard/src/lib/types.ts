/** Shared domain types for the Fencepost dashboard. */
import { labelMap } from '$lib/i18n/translate';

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

/**
 * What a policy rule may say: the five verdicts plus pay-per-crawl (beta)
 * "charge" — verified AI crawlers get HTTP 402 + a price until they declare
 * they will pay. Never a verdict: decide reports a charge as allow or block.
 */
export type PolicyAction = Action | 'charge';

export const POLICY_ACTIONS: PolicyAction[] = [...ACTIONS, 'charge'];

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

/** Groups a price can apply to. Search engines are never charged; unverified
 * automation and unknown traffic have nobody to bill. */
export const CHARGEABLE_GROUPS: FamilyGroup[] = ['ai_training', 'ai_search', 'ai_agent'];

export const GROUP_LABELS = labelMap<FamilyGroup>({
	search_engine: 'group.search_engine',
	ai_training: 'group.ai_training',
	ai_search: 'group.ai_search',
	ai_agent: 'group.ai_agent',
	unverified_automation: 'group.unverified_automation',
	unknown: 'group.unknown'
});

/** Human-readable labels for verdicts (chart legends, tooltips, tables). */
export const VERDICT_LABELS = labelMap<Verdict>({
	human: 'verdict.human',
	verified_search: 'verdict.verified_search',
	verified_ai_crawler: 'verdict.verified_ai_crawler',
	unverified_automation: 'verdict.unverified_automation',
	unknown: 'verdict.unknown'
});

/** Policy action words (badges, dropdowns, diff lines). */
export const ACTION_LABELS = labelMap<PolicyAction>({
	allow: 'action.allow',
	limit: 'action.limit',
	cache: 'action.cache',
	tarpit: 'action.tarpit',
	block: 'action.block',
	charge: 'action.charge'
});

export const PURPOSE_LABELS = labelMap<Purpose>({
	training: 'purpose.training',
	search: 'purpose.search',
	agent: 'purpose.agent'
});

/**
 * Fixed verdict → chart color mapping. Color follows the entity, never the
 * rank; the palette is validated for CVD-safe adjacency in VERDICTS order on
 * --bg-panel (see tokens.css).
 */
export const VERDICT_COLORS: Record<Verdict, string> = {
	human: 'var(--cat-1)',
	verified_search: 'var(--cat-2)',
	verified_ai_crawler: 'var(--cat-3)',
	unverified_automation: 'var(--cat-4)',
	unknown: 'var(--cat-5)'
};

/** The verdict a family group's traffic classifies as. */
export const GROUP_VERDICT: Record<FamilyGroup, Verdict> = {
	search_engine: 'verified_search',
	ai_training: 'verified_ai_crawler',
	ai_search: 'verified_ai_crawler',
	ai_agent: 'verified_ai_crawler',
	unverified_automation: 'unverified_automation',
	unknown: 'unknown'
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
	/** share of this family's requests that passed rdns/ip verification, 0..100 */
	verifiedPct: number;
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

/** The headline numbers for one period. */
export interface StatSnapshot {
	requests: number;
	automatedPct: number;
	blocked: number;
	/** share of automated traffic that passed operator verification, 0..100 */
	verifiedPct: number;
}

export interface OverviewStats extends StatSnapshot {
	/** The same numbers for the immediately preceding period of equal length. */
	previous: StatSnapshot;
	/** % change vs `previous`, one decimal. */
	deltas: { requests: number; automatedPct: number; blocked: number; verifiedPct: number };
	/** Set by the control plane when no analytics store serves this site's region. */
	demo?: boolean;
}

/** Current + previous period of the per-verdict bucketed series. */
export interface ClassificationSeries {
	current: UsagePoint[];
	previous: UsagePoint[];
}

/** Method / status-class / decision-mode mix of the sampled events. */
export interface HttpMix {
	methods: Array<{ method: string; requests: number }>;
	statuses: Array<{ klass: '2xx' | '3xx' | '4xx' | '5xx'; requests: number }>;
	/** policy decisions by mode */
	modes: { monitor: number; enforce: number };
}

/** Per-route traffic with its classification mix. */
export interface RouteBreakdown {
	pattern: string;
	requests: number;
	counts: Record<Verdict, number>;
}

/** One bin of the automation-score distribution (score is 0..100 here). */
export interface ScoreBucket {
	from: number;
	to: number;
	count: number;
}

export interface SdkHealth {
	decisionP50Ms: number;
	decisionP99Ms: number;
	fastPathRatio: number; // 0..1 share of decisions answered from the fast path
	eventsSampled: number;
	latency: Array<{ ts: string; p50: number; p99: number }>;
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
	actions: Partial<Record<FamilyGroup, PolicyAction>>;
	/** Pay-per-crawl prices (USD per request) for groups this route charges. */
	prices?: Partial<Record<FamilyGroup, number>>;
}

/** Pay-per-crawl (beta) pricing. Route prices beat group prices beat the default. */
export interface ChargeConfig {
	default_price_usd?: number;
	prices?: Partial<Record<FamilyGroup, number>>;
	/** What unverified traffic on a charge rule gets instead (default block). */
	fallback?: Action;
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
	default_actions: Record<FamilyGroup, PolicyAction>;
	routes: RouteRule[];
	allowlist: AllowlistEntry[];
	charge?: ChargeConfig;
}

/** `ok` = connected (reported within 10 minutes), `stale` = silent longer, `never` = never seen. */
export type SdkHeartbeat = 'ok' | 'stale' | 'never';

export interface SdkStatus {
	heartbeat: SdkHeartbeat;
	lastSeen: string | null;
	sdkVersion: string | null;
	fastPathVersion: number | null;
	siteKey: string;
}

/** Mirrors apps/control models.ALERT_KINDS (block_rate spelled the dashboard way). */
export type AlertKind =
	| 'new_family'
	| 'spike'
	| 'block_rate_change'
	| 'low_confidence'
	| 'weekly_digest'
	| 'anomaly'
	| 'content_theft';

export interface AlertRule {
	/** `sys_<kind>` for a system alert that has no stored row yet (on, defaults). */
	id: string;
	kind: AlertKind;
	label: string;
	/** Plain-language "fires when", with the effective threshold. */
	threshold: string;
	/** Stored override; null = the kind's default. */
	thresholdValue: number | null;
	enabled: boolean;
	/** Fired by its own scan, one per site; can be paused, not deleted. */
	system: boolean;
	/** Destination ids; system rules may also hold `owner` (email the org owner). */
	destinations: string[];
	/** Inline destinations set through the management API (not editable here). */
	apiDestinations: number;
	createdAt: string | null;
}

export type DestinationKind = 'email' | 'slack' | 'webhook';

export interface AlertDestination {
	id: string;
	kind: DestinationKind;
	/** Email address, or a masked webhook hint (the URL itself is a secret). */
	target: string;
	label: string | null;
	enabled: boolean;
	createdAt: string | null;
	/** Rules that deliver here. */
	rules: number;
	/** Webhooks: when the signing secret was last rotated. */
	secretRotatedAt?: string | null;
	/** Webhooks: the signing secret, only in the create/rotate answer. */
	secret?: string;
}

/** One attempt in a webhook's delivery log. */
export type DeliveryState = 'pending' | 'retrying' | 'retried' | 'delivered' | 'failed';

export interface WebhookDelivery {
	id: string;
	at: string;
	eventId: string;
	eventType: string;
	kind: string;
	attempt: number;
	ok: boolean;
	statusCode: number | null;
	error: string | null;
	durationMs: number;
	/** The event's queue state; `attempt` 0 = queued, no attempt yet. */
	state: DeliveryState;
	nextAttemptAt: string | null;
}

export interface AlertEvent {
	id: string;
	ts: string;
	kind: AlertKind;
	ruleId: string | null;
	message: string;
	delivered: string[]; // "email:<address>" / "slack:<masked hook>"
}

export interface Invoice {
	id: string;
	number?: string | null;
	date: string;
	/** Major currency units (EUR, despite the historical name). */
	amountUsd: number;
	amountCents?: number;
	status: 'paid' | 'open' | 'void' | 'draft' | 'uncollectible';
	/** Hosted invoice / downloadable document. */
	url?: string | null;
}

export type { PlanId } from '$lib/plans';
import type { FeatureKey, PlanId } from '$lib/plans';

export interface PlanOption {
	id: PlanId;
	name: string;
	priceEur: number;
	/** "from 399 €" (Agency). */
	priceFrom?: boolean;
	maxSites: number | null;
	/** Classified requests (decisions) included per month. */
	includedDecisions: number;
	/** The feature matrix row of this plan (services/plans.py). */
	features?: Record<FeatureKey, boolean>;
}

export interface SubscriptionInfo {
	id: string;
	status: 'active' | 'trialing' | 'past_due' | 'unpaid' | 'incomplete' | 'canceled' | string;
	currentPeriodEnd: string | null;
	cancelAtPeriodEnd: boolean;
}

/** GET /api/v1/billing — mirrors apps/control api/billing.py dashboard_billing. */
export interface BillingInfo {
	plan: string;
	planId: PlanId;
	/** The plan's monthly price in EUR (field name kept for older clients). */
	pricePerMonthUsd: number;
	currency: 'EUR';
	includedRequests: number;
	usedRequests: number;
	overageCents: number;
	/** Overage per additional 1M requests, pro-rated to the cent (services/plans.py). */
	overagePer1mCents: number;
	/** Pay-per-crawl commission on settled tolls (settlement not live). */
	commissionPct?: number;
	/** What the org's plan may do. */
	features?: Record<FeatureKey, boolean>;
	priceFrom?: boolean;
	trialPlan?: PlanId;
	spendCapUsd: number;
	/** null = no cap set. */
	spendCapCents: number | null;
	trialDaysLeft: number;
	trialEndsAt: string | null;
	graceUntil: string | null;
	sitesSuspended: boolean;
	subscription: SubscriptionInfo | null;
	invoices: Invoice[];
	/** Deprecated: portal sessions are created on demand (POST /billing/portal). */
	portalUrl: string;
	plans: PlanOption[];
	canManage: boolean;
	manageReason: string | null;
	hasBillingAccount: boolean;
	testMode: boolean;
	demo?: boolean;
}

/** Mirrors apps/control models.ROLES. */
export type Role = 'owner' | 'admin' | 'member';

export interface Member {
	id: string;
	name: string;
	email: string;
	role: Role;
	/** The signed-in caller. */
	you: boolean;
	/** Two-factor authentication is on for this member's account. */
	mfaEnabled?: boolean;
}

export interface ApiToken {
	id: string;
	label: string;
	prefix: string;
	createdAt: string;
	lastUsed: string | null;
	/** YYYY-MM-DD, or null for a token that never expires. */
	expiresAt: string | null;
}

export interface OrgSettings {
	orgName: string;
	dataRegion: 'eu-central' | 'us-east';
	retentionDays: 30 | 90 | 365;
	/** Org-wide "require two-factor" (apps/control services/org_mfa.py). */
	mfaRequired?: boolean;
	mfaGraceDays?: MfaGraceDays;
	mfaRequiredAt?: string | null;
	/** When members without two-factor are limited to enrolment. */
	mfaDeadline?: string | null;
}

/** The grace periods an owner can choose before the requirement applies. */
export type MfaGraceDays = 0 | 7 | 14;
