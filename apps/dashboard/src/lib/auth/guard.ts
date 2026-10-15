/**
 * The (app) shell's entry decision. Pure, so the rules are tested without a
 * browser:
 *
 * - no control plane configured, or it cannot be reached → render (the API
 *   client serves its mock, exactly as before sign-in existed)
 * - open-dashboard (lab) mode → render, no session involved
 * - no session → `/login?next=<this page>`
 * - signed in, but no org has a site yet → the onboarding wizard
 * - otherwise → render
 */
import type { AuthConfig, Me } from '../api/auth';
import { loginHref } from './next';

export type GuardInput = {
	controlConfigured: boolean;
	/** null: /auth/config could not be loaded (unreachable or older control plane). */
	config: AuthConfig | null;
	/** null: no session. 'error': /auth/me failed for another reason. */
	me: Me | null | 'error';
	/** pathname + search of the page being opened. */
	path: string;
};

export type GuardResult =
	{ kind: 'render'; mode: 'mock' | 'open' | 'session' } | { kind: 'redirect'; to: string };

export function needsOnboarding(me: Me): boolean {
	return me.orgs.every((o) => (o.sites ?? 0) === 0);
}

export function decideGuard({ controlConfigured, config, me, path }: GuardInput): GuardResult {
	if (!controlConfigured || config === null) return { kind: 'render', mode: 'mock' };
	if (config.open_dashboard) return { kind: 'render', mode: 'open' };
	if (me === null) return { kind: 'redirect', to: loginHref(path) };
	if (me === 'error') return { kind: 'render', mode: 'mock' };
	if (needsOnboarding(me)) return { kind: 'redirect', to: '/onboarding' };
	return { kind: 'render', mode: 'session' };
}
