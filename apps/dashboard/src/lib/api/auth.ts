/**
 * Session, sign-in and onboarding calls (apps/control api/auth.py, orgs.py,
 * sites.py, keys.py). Unlike `./index.ts` there is no mock fallback: a failed
 * call throws an `ApiError`, because guessing would sign people in or out.
 * Auth endpoints are JSON POSTs with the session cookie (`credentials:
 * 'include'`).
 */
import { t } from '$lib/i18n/translate';
import { env } from '$env/dynamic/public';
import type { PlanId, SdkStatus } from '../types';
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
	open_dashboard: boolean;
	github: boolean;
	environment: string;
	/** True only in dev/test without real email delivery; see `dev_link`. */
	dev_links: boolean;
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
}

export interface Me {
	id: string;
	email: string;
	name?: string | null;
	orgs: MeOrg[];
	mfa_enabled?: boolean;
	/** The session's CSRF token (sent back on every mutating call). */
	csrf_token?: string | null;
	/** When the dashboard tour was finished or dismissed; null = not yet ($lib/tour). */
	tour_completed_at?: string | null;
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
		readonly code: string | null = null
	) {
		super(message);
	}
}

/** Turn a FastAPI error body into a message and optional code. */
export function parseDetail(status: number, body: unknown): ApiError {
	const detail = (body as { detail?: unknown } | null)?.detail;
	if (typeof detail === 'string') return new ApiError(status, detail);
	if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
		const d = detail as { code?: unknown; message?: unknown };
		return new ApiError(
			status,
			typeof d.message === 'string'
				? d.message
				: t('auth.requestFailed', { status: String(status) }),
			typeof d.code === 'string' ? d.code : null
		);
	}
	if (Array.isArray(detail) && detail.length > 0) {
		const first = detail[0] as { msg?: unknown; loc?: unknown };
		const field = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1]) : '';
		const msg = typeof first.msg === 'string' ? first.msg : t('auth.invalidInput');
		return new ApiError(status, field ? `${field}: ${msg}` : msg, 'validation');
	}
	return new ApiError(status, t('auth.requestFailed', { status: String(status) }));
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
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
			return remember(await call<Me>('GET', '/auth/me'));
		} catch (e) {
			if (e instanceof ApiError && e.status === 401) return null;
			throw e;
		}
	},
	requestLink: (email: string, next: string) =>
		call<LinkSent>('POST', '/auth/magic-link', { email, next }),
	signup: (body: {
		email: string;
		name: string;
		org_name: string;
		accept_terms: boolean;
		next: string;
		/** From `/signup?plan=`; stored on the first org as `intended_plan`. */
		plan?: PlanId;
	}) => call<LinkSent>('POST', '/auth/signup', body),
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
	githubUrl: (next: string) => `${controlBase()}/auth/github?next=${encodeURIComponent(next)}`
};

export const onboardingApi = {
	createOrg: (name: string) => call<OrgOut>('POST', '/api/v1/orgs', { name }),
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
