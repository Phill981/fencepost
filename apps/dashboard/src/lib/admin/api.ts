/**
 * The admin panel's calls (apps/control admin/api.py). No mock fallback:
 * the panel shows live data or the reason it cannot. Refusals carry a
 * `code` (`not_admin`, `mfa_not_enrolled`, `mfa_required`) the shell
 * branches on.
 */
import type { DsrApi, DsrReceipt, DsrSearch } from '$lib/api/dsr';
import { controlBase, hasControlPlane } from '$lib/api/request';
import { csrfHeaders, setCsrfToken } from '$lib/api/csrf';
import { serverErrorText } from '$lib/i18n/server';
import { t } from '$lib/i18n/translate';
import type { LegalDoc } from '$lib/legal/types';

export { hasControlPlane };

const TIMEOUT_MS = 15000;

export class AdminError extends Error {
	constructor(
		message: string,
		readonly status: number,
		readonly code: string | null = null
	) {
		super(message);
	}
}

export function errorOf(status: number, body: unknown): AdminError {
	const detail = (body as { detail?: unknown } | null)?.detail;
	const translated = serverErrorText(body);
	if (typeof detail === 'string') return new AdminError(translated ?? detail, status);
	if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
		const d = detail as { code?: unknown; message?: unknown };
		return new AdminError(
			translated ??
				(typeof d.message === 'string'
					? d.message
					: t('common.answered', { status: String(status) })),
			status,
			typeof d.code === 'string' ? d.code : null
		);
	}
	if (Array.isArray(detail) && detail.length) {
		const first = detail[0] as { msg?: unknown };
		if (typeof first.msg === 'string')
			return new AdminError(translated ?? first.msg, status, 'validation');
	}
	return new AdminError(t('common.answered', { status: String(status) }), status);
}

export async function adminCall<T>(method: string, path: string, body?: unknown): Promise<T> {
	let res: Response;
	try {
		res = await fetch(`${controlBase()}${path}`, {
			method,
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: {
				accept: 'application/json',
				...(body === undefined ? {} : { 'content-type': 'application/json' }),
				...csrfHeaders(method)
			},
			body: body === undefined ? undefined : JSON.stringify(body)
		});
	} catch {
		throw new AdminError(t('common.unreachable'), 0);
	}
	if (!res.ok) {
		let parsed: unknown = null;
		try {
			parsed = await res.json();
		} catch {
			/* not JSON */
		}
		throw errorOf(res.status, parsed);
	}
	if (res.status === 204) return undefined as T;
	return (await res.json()) as T;
}

/* --- shapes (mirror admin/api.py and admin/kpis.py) -------------------------------- */

export interface AdminSession {
	user: { id: string; email: string; name: string | null };
	mfa_enrolled: boolean;
	mfa_fresh: boolean;
	expires_at: string | null;
	app_url: string;
	test_mode: boolean;
	csrf_token?: string;
}

export type Unavailable = { available: false; reason: string };
export interface Breakdown {
	available: true;
	rows: { key: string; count: number }[];
	unknown: number;
}

export interface Overview {
	users: number;
	orgs: number;
	users_suspended: number;
	orgs_suspended: number;
	new_users_7d: number;
	new_users_30d: number;
	active_7d: number;
	active_30d: number;
	daily: { date: string; users: number; orgs: number }[];
	weekly: { week: string; users: number; orgs: number }[];
	by_plan: Breakdown;
	by_country: Breakdown | Unavailable;
	by_company_size: Breakdown | Unavailable;
	by_goal: Breakdown | Unavailable;
	by_role: Breakdown | Unavailable;
	by_heard_about: Breakdown | Unavailable;
}

export interface FunnelStep {
	step: string;
	available: boolean;
	count: number | null;
	conversion_pct?: number | null;
	of_signups_pct?: number | null;
}
export interface FunnelSummary {
	users: number;
	steps: FunnelStep[];
	median_hours: Record<string, number | null>;
}
export interface Funnel {
	steps: string[];
	total: FunnelSummary;
	cohorts: (FunnelSummary & { week: string })[];
	notes: Record<string, string | null>;
}

export interface Revenue {
	test_mode: boolean;
	currency: string;
	mrr_cents: number;
	arr_cents: number;
	by_plan: { plan: string; subscriptions: number; mrr_cents: number; price_from: boolean }[];
	subscriptions: { active: number; past_due: number; canceled: number };
	cancel_at_period_end: number;
	in_grace: number;
	trials: { running: number; started: number; converted: number; expired: number };
	overage: { projected_month_cents: number };
	pay_per_crawl: PayPerCrawlMonths | Unavailable;
	invoices:
		| {
				available: true;
				by_status: Record<string, { count: number; amount_cents: number }>;
				overage_cents: number;
		  }
		| Unavailable;
}

/** Pay-per-crawl stage 0 per month (informational, nothing settled). */
export interface PayPerCrawlMonths {
	available: true;
	settlement: 'not_live';
	currency: 'usd';
	commission_pct: number;
	months: {
		month: string;
		requests: number;
		gross_micros: number;
		commission_micros: number;
		sites: number;
	}[];
	errors: string[];
}

export interface CrawlLedger {
	available: true;
	days: number;
	requests: Record<string, number>;
	amount_micros: Record<string, number>;
	billable_micros: number;
	commission_pct: number;
	commission_micros: number;
	errors: string[];
}

export interface Usage {
	decisions_30d: number;
	daily: { date: string; decisions: number }[];
	by_plan: { plan: string; decisions: number }[];
	top_sites: {
		site_id: string;
		site: string;
		org_id: string;
		org: string;
		plan: string;
		decisions: number;
	}[];
	near_limit: {
		org_id: string;
		org: string;
		plan: string;
		decisions: number;
		included: number;
		pct: number;
	}[];
	near_limit_pct: number;
	crawl_ledger: CrawlLedger | Unavailable;
}

export interface SystemInfo {
	control: { ok: boolean; db_ms: number };
	decide:
		Unavailable | { available: true; ok: boolean; status?: number; ms?: number; error?: string };
	pipeline:
		| Unavailable
		| {
				region: string;
				ok: boolean;
				last_event_lag_s?: number | null;
				events_24h?: number;
				error?: string;
		  }[];
	scheduler: boolean;
	broadcast_queue: Record<string, number>;
	errors: { at: string; level: string; logger: string; message: string }[];
}

export interface OrgRef {
	id: string;
	name: string;
	plan: string;
	role: string;
	suspended?: boolean;
}

export interface UserRow {
	id: string;
	email: string;
	name: string | null;
	created_at: string;
	is_admin: boolean;
	mfa_enabled: boolean;
	suspended: boolean;
	last_seen_at: string | null;
	orgs: OrgRef[];
}

export interface AuditEntry {
	id: string;
	at: string;
	actor: string;
	action: string;
	target_type: string;
	target_id: string;
	before: Record<string, unknown> | null;
	after: Record<string, unknown> | null;
	note: string | null;
}

export interface UserDetail extends Omit<UserRow, 'last_seen_at'> {
	first_name: string | null;
	last_name: string | null;
	suspended_at: string | null;
	email_verified_at: string | null;
	heard_about: string | null;
	sessions: {
		id: string;
		created_at: string;
		last_seen_at: string;
		expires_at: string;
		user_agent: string | null;
		mfa_verified_at: string | null;
		live: boolean;
	}[];
	consents: {
		document: string;
		version: string;
		accepted_at: string;
		source: string;
		ip_prefix: string | null;
	}[];
	pending_reaccept: string[];
	audit: AuditEntry[];
	activity: { at: string; org_id: string; action: string; target: string }[];
}

export interface OrgRow {
	id: string;
	name: string;
	plan: string;
	created_at: string;
	trial_ends_at: string | null;
	subscription_status: string | null;
	cancel_at_period_end: boolean;
	grace_until: string | null;
	suspended: boolean;
	plan_override_at: string | null;
	region: string;
	country: string | null;
	company_size: string | null;
	members: number;
	sites: number;
	owner: string | null;
	decisions_month: number;
}

export interface OrgDetail extends Omit<OrgRow, 'members' | 'sites' | 'owner' | 'decisions_month'> {
	stripe_customer_id: string | null;
	stripe_subscription_id: string | null;
	current_period_end: string | null;
	test_mode: boolean;
	members: { id: string; email: string; name: string | null; role: string; is_admin: boolean }[];
	sites: {
		id: string;
		name: string;
		domains: string[];
		status: string;
		data_region: string;
		created_at: string;
		keys: number;
		last_seen_at: string | null;
	}[];
	invoices:
		| { id: string; number: string; status: string; total_cents: number; created: string | null }[]
		| null;
	audit: AuditEntry[];
	activity: { at: string; actor: string; action: string; target: string }[];
}

export type LegalSlug = 'imprint' | 'terms' | 'privacy';
export type Locale2 = 'de' | 'en';

export interface LegalRow {
	id: string;
	document: LegalSlug;
	locale: Locale2;
	version: string;
	status: 'draft' | 'published';
	body: LegalDoc;
	summary_of_changes: string | null;
	material_change: boolean;
	effective_at: string | null;
	published_at: string | null;
	updated_at: string | null;
	updated_by: string | null;
}

export interface LegalDetail {
	document: LegalSlug;
	published: Record<Locale2, LegalRow | null>;
	drafts: Record<Locale2, LegalRow | null>;
	history: {
		version: string;
		published_at: string | null;
		effective_at: string | null;
		material_change: boolean;
		summary: Partial<Record<Locale2, string | null>>;
		bodies: Partial<Record<Locale2, LegalDoc>>;
	}[];
	company: Record<string, string>;
	broadcastable: boolean;
}

export interface Broadcast {
	id: string;
	document: string;
	version: string;
	audience: 'all' | 'owners';
	status: 'queued' | 'running' | 'done' | 'paused';
	total: number;
	created_by: string | null;
	created_at: string;
	started_at: string | null;
	finished_at: string | null;
	counts: { pending: number; sending: number; sent: number; failed: number } | null;
}

export interface BroadcastDetail extends Broadcast {
	recipients: {
		id: string;
		user_id: string;
		email: string;
		locale: string;
		status: string;
		attempts: number;
		error: string | null;
		sent_at: string | null;
	}[];
}

export interface DeletePreview {
	confirm_required: true;
	confirm_token: string;
	will_delete: Record<string, number>;
	sole_owner_of?: { id: string; name: string }[];
}

const enc = encodeURIComponent;

/** Data-subject requests for one org from the admin panel (same shapes as the owner API). */
export function adminDsrApi(orgId: string): DsrApi {
	const base = `/admin/v1/orgs/${enc(orgId)}/ip-prefix`;
	return {
		search: (body) => adminCall<DsrSearch>('POST', `${base}/search`, body),
		remove: (body) => adminCall<DsrReceipt>('POST', `${base}/delete`, body)
	};
}

export const admin = {
	session: async () => {
		const s = await adminCall<AdminSession>('GET', '/admin/v1/session');
		if (s.csrf_token) setCsrfToken(s.csrf_token);
		return s;
	},
	stepUp: (code: string) =>
		adminCall<{ mfa_fresh: boolean; expires_at: string }>('POST', '/admin/v1/session/step-up', {
			code
		}),
	/** Local dev only (404 elsewhere): a listed admin address is signed in at once. */
	devLogin: async (email: string) => {
		const res = await adminCall<{ ok: true; csrf_token?: string }>(
			'POST',
			'/admin/auth/dev-login',
			{ email }
		);
		if (res.csrf_token) setCsrfToken(res.csrf_token);
		return res;
	},
	requestLink: (email: string) =>
		adminCall<{ sent: true; dev_link?: string }>('POST', '/admin/auth/magic-link', { email }),
	verify: async (token: string) => {
		const res = await adminCall<{ mfa_required?: boolean; next: string; csrf_token?: string }>(
			'POST',
			'/auth/verify',
			{ token }
		);
		if (res.csrf_token) setCsrfToken(res.csrf_token);
		return res;
	},
	verifyMfa: async (code: string) => {
		const res = await adminCall<{ next: string; csrf_token?: string }>('POST', '/auth/mfa/verify', {
			code
		});
		if (res.csrf_token) setCsrfToken(res.csrf_token);
		return res;
	},
	logout: () => adminCall<void>('POST', '/auth/logout'),
	overview: () => adminCall<Overview>('GET', '/admin/v1/kpis/overview'),
	funnel: () => adminCall<Funnel>('GET', '/admin/v1/kpis/funnel'),
	revenue: () => adminCall<Revenue>('GET', '/admin/v1/kpis/revenue'),
	usage: () => adminCall<Usage>('GET', '/admin/v1/kpis/usage'),
	system: () => adminCall<SystemInfo>('GET', '/admin/v1/kpis/system'),
	users: () => adminCall<{ rows: UserRow[]; truncated: boolean }>('GET', '/admin/v1/users'),
	user: (id: string) => adminCall<UserDetail>('GET', `/admin/v1/users/${enc(id)}`),
	userAction: (id: string, action: string, body: unknown = {}) =>
		adminCall<Record<string, unknown>>('POST', `/admin/v1/users/${enc(id)}/${action}`, body),
	orgs: () => adminCall<{ rows: OrgRow[]; truncated: boolean }>('GET', '/admin/v1/orgs'),
	org: (id: string) => adminCall<OrgDetail>('GET', `/admin/v1/orgs/${enc(id)}`),
	orgAction: (id: string, action: string, body: unknown = {}) =>
		adminCall<Record<string, unknown>>('POST', `/admin/v1/orgs/${enc(id)}/${action}`, body),
	audit: () => adminCall<{ rows: AuditEntry[] }>('GET', '/admin/v1/audit'),
	legal: () =>
		adminCall<{
			documents: {
				document: LegalSlug;
				version: string | null;
				published_at: string | null;
				material_change: boolean;
				drafts: Locale2[];
				consents: number | null;
			}[];
		}>('GET', '/admin/v1/legal'),
	legalDoc: (doc: LegalSlug) => adminCall<LegalDetail>('GET', `/admin/v1/legal/${doc}`),
	saveDraft: (doc: LegalSlug, locale: Locale2, body: LegalDoc) =>
		adminCall<LegalRow>('PUT', `/admin/v1/legal/${doc}/draft/${locale}`, { body }),
	discardDraft: (doc: LegalSlug, locale: Locale2) =>
		adminCall<void>('DELETE', `/admin/v1/legal/${doc}/draft/${locale}`),
	publish: (
		doc: LegalSlug,
		body: {
			summary: Partial<Record<Locale2, string>>;
			material_change: boolean;
			effective_at: string | null;
			audience: 'all' | 'owners' | null;
		}
	) =>
		adminCall<{ version: string; broadcast: Broadcast | null }>(
			'POST',
			`/admin/v1/legal/${doc}/publish`,
			body
		),
	company: () =>
		adminCall<{ stored: Record<string, string>; defaults: Record<string, string>; keys: string[] }>(
			'GET',
			'/admin/v1/company'
		),
	saveCompany: (data: Record<string, string>) =>
		adminCall<{ stored: Record<string, string> }>('PUT', '/admin/v1/company', { data }),
	broadcasts: () => adminCall<{ rows: Broadcast[] }>('GET', '/admin/v1/broadcasts'),
	broadcast: (id: string) => adminCall<BroadcastDetail>('GET', `/admin/v1/broadcasts/${enc(id)}`),
	broadcastAction: (id: string, action: 'retry' | 'pause' | 'resume') =>
		adminCall<Broadcast>('POST', `/admin/v1/broadcasts/${enc(id)}/${action}`)
};
