/**
 * Session, sign-in and onboarding calls (apps/control api/auth.py, orgs.py,
 * sites.py, keys.py). Unlike `./index.ts` there is no mock fallback: a failed
 * call throws an `ApiError`, because guessing would sign people in or out.
 * Auth endpoints are JSON POSTs with the session cookie (`credentials:
 * 'include'`).
 */
import { i18n, isLocale, setLocale, type Locale } from '$lib/i18n/locale.svelte';
import { serverErrorText } from '$lib/i18n/server';
import { t } from '$lib/i18n/translate';
import { env } from '$env/dynamic/public';
import type { PlanId, SdkStatus } from '../types';
import { rememberLinkRequest } from '$lib/auth/requested-link';
import { csrfHeaders, setCsrfToken } from './csrf';

const TIMEOUT_MS = 5000;

export function controlBase(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

export function hasControlPlane(): boolean {
	return controlBase() !== '';
}

/* Types — mirror apps/control api/auth.py */

export interface AuthConfig {
	github: boolean;
	environment: string;
	/** True only in dev/test without real email delivery; see `dev_link`. */
	dev_links: boolean;
	/** The control plane refuses throwaway-mail domains at sign-up. */
	block_disposable_emails?: boolean;
}

export interface MeOrg {
	id: string;
	name: string;
	plan?: string;
	role: 'owner' | 'admin' | 'member';
	sites?: number;
	/** The plan picked on the pricing page before sign-up ($lib/onboarding/plan.ts). */
	intended_plan?: string | null;
	trial_ends_at?: string | null;
	/** The org has a live Stripe subscription (plan changes go through the portal). */
	subscribed?: boolean;
	/** Company details from sign-up step 2 (Settings → Company). */
	region?: string;
	country?: string | null;
	vat_id?: string | null;
	website?: string | null;
	company_size?: string | null;
	primary_goals?: string[];
	/** The org requires two-factor for every member (Settings → Organization). */
	mfa_required?: boolean;
	mfa_deadline?: string | null;
	/** Past the deadline without two-factor: only enrolment works for this org. */
	mfa_restricted?: boolean;
}

export interface Me {
	id: string;
	email: string;
	name?: string | null;
	first_name?: string | null;
	last_name?: string | null;
	job_role?: string | null;
	heard_about?: string | null;
	email_verified_at?: string | null;
	marketing_opt_in?: boolean;
	marketing_opt_in_at?: string | null;
	/** false: unsubscribed from notification emails (alerts, digests). */
	notification_emails?: boolean;
	is_admin?: boolean;
	/** Sign-up step 2 is still open: no org yet. */
	needs_company?: boolean;
	/** No terms/privacy acceptance on record yet; step 2 (or the invite) asks. */
	consent_missing?: boolean;
	orgs: MeOrg[];
	mfa_enabled?: boolean;
	/** An org requires two-factor and its grace period is over: enrolment only. */
	mfa_restricted?: boolean;
	/** While two-factor is off: the earliest deadline an org set (null: none). */
	mfa_deadline?: string | null;
	/** The session's CSRF token (sent back on every mutating call). */
	csrf_token?: string | null;
	/** When the dashboard tour was finished or dismissed; null = not yet ($lib/tour). */
	tour_completed_at?: string | null;
	/** IANA zone for dates; null = the browser's zone (Settings → Language and region). */
	timezone?: string | null;
	/** App + email language; null = follow the browser ($lib/auth/locale.ts). */
	locale?: Locale | null;
	/** An email change waiting for the link sent to the new address. */
	pending_email?: { email: string; expires_at: string | null } | null;
}

export interface LinkPreview {
	email: string;
	/** A sign-up link: opening it creates the account. */
	signup: boolean;
}

export interface LinkSent {
	sent: true;
	/** Present only when the control plane runs in dev/test (emails are never sent there). */
	dev_link?: string;
}

export interface Verified {
	ok: true;
	next: string;
	created: boolean;
	/** The account has two-factor authentication: no session yet, `verifyMfa` next. */
	mfa_required?: boolean;
	csrf_token?: string;
}

export interface MfaVerified {
	ok: true;
	next: string;
	csrf_token?: string;
}

function remember<T extends { csrf_token?: string | null }>(body: T): T {
	if (body.csrf_token) setCsrfToken(body.csrf_token);
	return body;
}

export interface OrgOut {
	id: string;
	name: string;
	plan: string;
	intended_plan?: string | null;
	region?: string;
	country?: string | null;
	vat_id?: string | null;
	website?: string | null;
	company_size?: string | null;
	primary_goals?: string[] | null;
}

export interface CompanyBody {
	company_name: string;
	website: string;
	country: string;
	vat_id?: string | null;
	job_role: string;
	company_size: string;
	primary_goals: string[];
	heard_about?: string | null;
	plan?: PlanId;
	first_name?: string;
	last_name?: string;
	accept_terms?: boolean;
	marketing_opt_in?: boolean;
}

export interface ProfilePatch {
	first_name?: string;
	last_name?: string;
	job_role?: string;
	heard_about?: string;
	marketing_opt_in?: boolean;
	notification_emails?: boolean;
	/** IANA zone name; '' clears it. */
	timezone?: string;
}

export interface OrgPatch {
	name?: string;
	website?: string;
	country?: string;
	vat_id?: string;
	company_size?: string;
	primary_goals?: string[];
}

export interface MfaStatus {
	enabled: boolean;
	pending: boolean;
	recovery_codes_remaining: number;
}

export interface MfaEnrollment {
	secret: string;
	otpauth_uri: string;
	/** A data: URI (SVG). */
	qr_svg: string;
}

export interface SiteOut {
	id: string;
	org_id: string;
	name: string;
	domains: string[];
	data_region?: string;
}

export interface ApiKeyOut {
	id: string;
	prefix: string;
	type: 'live' | 'test';
	created_at: string;
}

export interface ApiKeyWithSecret extends ApiKeyOut {
	secret: string;
}

export class ApiError extends Error {
	constructor(
		readonly status: number,
		message: string,
		/** Machine-readable reason, e.g. `expired` | `used` | `invalid` for sign-in links. */
		readonly code: string | null = null,
		/** The form field the server refused (sign-up validation), if any. */
		readonly field: string | null = null
	) {
		super(message);
	}
}

/** Turn a FastAPI error body into a message and optional code. */
export function parseDetail(status: number, body: unknown): ApiError {
	const detail = (body as { detail?: unknown } | null)?.detail;
	const translated = serverErrorText(body);
	if (typeof detail === 'string') return new ApiError(status, translated ?? detail);
	if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
		const d = detail as { code?: unknown; message?: unknown; field?: unknown };
		return new ApiError(
			status,
			translated ??
				(typeof d.message === 'string'
					? d.message
					: t('auth.requestFailed', { status: String(status) })),
			typeof d.code === 'string' ? d.code : null,
			typeof d.field === 'string' ? d.field : null
		);
	}
	if (Array.isArray(detail) && detail.length > 0) {
		const first = detail[0] as { msg?: unknown; loc?: unknown };
		const field = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1]) : '';
		const msg = typeof first.msg === 'string' ? first.msg : t('auth.invalidInput');
		return new ApiError(
			status,
			translated ?? (field ? `${field}: ${msg}` : msg),
			'validation',
			field || null
		);
	}
	return new ApiError(status, t('auth.requestFailed', { status: String(status) }));
}

/** A JSON call to the control plane with the session cookie and CSRF header; throws ApiError. */
export async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
	let res: Response;
	try {
		res = await fetch(`${controlBase()}${path}`, {
			method,
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: {
				'content-type': 'application/json',
				accept: 'application/json',
				...csrfHeaders(method)
			},
			body: body === undefined ? undefined : JSON.stringify(body)
		});
	} catch {
		throw new ApiError(0, t('auth.unreachableRetry'));
	}
	if (!res.ok) {
		let parsed: unknown = null;
		try {
			parsed = await res.json();
		} catch {
			/* no JSON body */
		}
		throw parseDetail(res.status, parsed);
	}
	if (res.status === 204) return undefined as T;
	return (await res.json()) as T;
}

export const auth = {
	config: () => call<AuthConfig>('GET', '/auth/config'),
	/**
	 * Whether the browser carries a session cookie, without a 401 in the
	 * console: `/auth/csrf` answers 200 with a null token when signed out.
	 * For marketing pages that only adapt their links; `me()` is the authority.
	 */
	hasSession: async (): Promise<boolean> =>
		(await call<{ token: string | null }>('GET', '/auth/csrf')).token !== null,
	/** The signed-in user, or null when there is no session (401). */
	me: async (): Promise<Me | null> => {
		try {
			const me = remember(await call<Me>('GET', '/auth/me'));
			// The account's language wins over the browser's ($lib/auth/locale.ts).
			if (isLocale(me.locale) && me.locale !== i18n.locale) setLocale(me.locale);
			return me;
		} catch (e) {
			if (e instanceof ApiError && e.status === 401) return null;
			throw e;
		}
	},
	/** `locale`: the email to an address without an account is in this language. */
	requestLink: async (email: string, next: string) => {
		const sent = await call<LinkSent>('POST', '/auth/magic-link', {
			email,
			next,
			locale: i18n.locale
		});
		rememberLinkRequest(email);
		return sent;
	},
	/** Sign-up step 1: nothing is stored until the emailed link is opened. */
	signup: async (body: {
		email: string;
		first_name: string;
		last_name: string;
		accept_terms: boolean;
		marketing_opt_in: boolean;
		next: string;
		/** From `/signup?plan=`; stored on the first org as `intended_plan`. */
		plan?: PlanId;
	}) => {
		const sent = await call<LinkSent>('POST', '/auth/signup', { ...body, locale: i18n.locale });
		rememberLinkRequest(body.email);
		return sent;
	},
	/** Whose account a link opens, without using it up (the confirm step). */
	previewLink: (token: string) => call<LinkPreview>('POST', '/auth/verify/preview', { token }),
	/** Sign-up step 2 (signed in, no org yet): creates the org and starts the trial. */
	company: (body: CompanyBody) =>
		call<{ org: OrgOut; next: string }>('POST', '/auth/signup/company', body),
	updateProfile: async (patch: ProfilePatch) =>
		remember(await call<Me>('PATCH', '/auth/profile', patch)),
	/** The account's language (app + emails); null = follow the browser. */
	setLocale: async (locale: Locale | null) =>
		remember(await call<Me>('PATCH', '/auth/me', { locale })),
	unsubscribe: (token: string) =>
		call<{ unsubscribed: true }>('POST', '/email/unsubscribe', { token }),
	verify: async (token: string) =>
		remember(await call<Verified>('POST', '/auth/verify', { token })),
	/** Second sign-in step: a 6-digit authenticator code or a recovery code. */
	verifyMfa: async (code: string) =>
		remember(await call<MfaVerified>('POST', '/auth/mfa/verify', { code })),
	logout: async () => {
		await call<void>('POST', '/auth/logout');
		setCsrfToken(null);
	},
	/** The first-login tour ended; either way it is not shown again. */
	tour: (state: 'done' | 'dismissed') =>
		call<{ state: string; tour_completed_at: string }>('POST', '/auth/tour', { state }),
	/** GitHub round trip; from sign-up the consent (and newsletter choice) travels along. */
	githubUrl: (next: string, signup?: { marketing: boolean }) =>
		`${controlBase()}/auth/github?next=${encodeURIComponent(next)}` +
		(signup ? `&accept_terms=1&marketing=${signup.marketing ? 1 : 0}` : '')
};

/** Two-factor authentication (apps/control api/mfa.py). */
export const mfaApi = {
	status: () => call<MfaStatus>('GET', '/auth/mfa'),
	enroll: () => call<MfaEnrollment>('POST', '/auth/mfa/enroll'),
	activate: (code: string) =>
		call<{ enabled: true; recovery_codes: string[] }>('POST', '/auth/mfa/activate', { code }),
	recoveryCodes: (code: string) =>
		call<{ recovery_codes: string[] }>('POST', '/auth/mfa/recovery-codes', { code }),
	disable: (code: string) => call<void>('POST', '/auth/mfa/disable', { code })
};

export const onboardingApi = {
	createOrg: (name: string) => call<OrgOut>('POST', '/api/v1/orgs', { name }),
	/** Settings → Company (admin+); validated like sign-up step 2. */
	updateOrg: (orgId: string, patch: OrgPatch) =>
		call<OrgOut>('PATCH', `/api/v1/orgs/${encodeURIComponent(orgId)}`, patch),
	/** The wizard's plan step changed its mind; the billed plan is untouched. */
	setIntendedPlan: (orgId: string, plan: PlanId) =>
		call<OrgOut>('PATCH', `/api/v1/orgs/${encodeURIComponent(orgId)}`, {
			intended_plan: plan
		}),
	sites: (orgId: string) =>
		call<SiteOut[]>('GET', `/api/v1/orgs/${encodeURIComponent(orgId)}/sites`),
	createSite: (orgId: string, body: { name: string; domains: string[]; data_region: string }) =>
		call<SiteOut>('POST', `/api/v1/orgs/${encodeURIComponent(orgId)}/sites`, body),
	keys: (siteId: string) =>
		call<ApiKeyOut[]>('GET', `/api/v1/sites/${encodeURIComponent(siteId)}/keys`),
	createKey: (siteId: string, type: 'live' | 'test') =>
		call<ApiKeyWithSecret>('POST', `/api/v1/sites/${encodeURIComponent(siteId)}/keys`, { type }),
	sdkStatus: (siteId: string) =>
		call<SdkStatus & { demo?: boolean }>(
			'GET',
			`/api/v1/sdk/status?site=${encodeURIComponent(siteId)}`
		)
};
