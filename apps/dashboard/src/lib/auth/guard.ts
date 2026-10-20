/**
 * The (app) shell's entry decision. Pure, so the rules are tested without a
 * browser. Product screens render only for a signed-in user; there is no
 * demo or open mode:
 *
 * - no control plane configured → "not configured" (a developer forgot
 *   PUBLIC_CONTROL_URL); never mock data
 * - the session check failed (unreachable, 5xx) → "unavailable" with a retry
 * - no session → `/login?next=<this page>`
 * - signed in, sign-up's company step still open → `/signup/company`
 * - signed in, but no org has a site yet → the onboarding wizard
 * - otherwise → render
 */
import type { Me } from '../api/auth';
import { loginHref } from './next';

export type GuardInput = {
	controlConfigured: boolean;
	/** null: no session. 'error': /auth/me failed for another reason. */
	me: Me | null | 'error';
	/** pathname + search of the page being opened. */
	path: string;
};

export type GuardResult =
	| { kind: 'render'; mode: 'session' }
	| { kind: 'redirect'; to: string }
	| { kind: 'unavailable'; reason: 'not-configured' | 'unreachable' };

export const COMPANY_PATH = '/signup/company';

export function needsOnboarding(me: Me): boolean {
	return me.orgs.every((o) => (o.sites ?? 0) === 0);
}

/** Sign-up step 2 is open: the account exists, its org does not yet. */
export function needsCompany(me: Me): boolean {
	return Boolean(me.needs_company) || me.orgs.length === 0;
}

export function decideGuard({ controlConfigured, me, path }: GuardInput): GuardResult {
	if (!controlConfigured) return { kind: 'unavailable', reason: 'not-configured' };
	if (me === 'error') return { kind: 'unavailable', reason: 'unreachable' };
	if (me === null) return { kind: 'redirect', to: loginHref(path) };
	if (needsCompany(me)) return { kind: 'redirect', to: COMPANY_PATH };
	if (needsOnboarding(me)) return { kind: 'redirect', to: '/onboarding' };
	return { kind: 'render', mode: 'session' };
}

/** An org's two-factor deadline has passed and this account has none: enrolment only. */
export function mfaLocked(me: Me | null): boolean {
	return Boolean(me?.mfa_restricted) && !me?.mfa_enabled;
}

/** The deadline to show in the grace-period banner, or null when there is nothing to do. */
export function mfaDue(me: Me | null): string | null {
	if (!me || me.mfa_enabled || mfaLocked(me)) return null;
	return me.mfa_deadline ?? null;
}
