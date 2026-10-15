/**
 * CSRF token for state-changing control-plane calls.
 *
 * The control plane refuses any cookie-authenticated POST/PUT/PATCH/DELETE
 * without `X-CSRF-Token` (apps/control/src/fencepost_control/middleware.py).
 * The token comes from the readable `fp_csrf` cookie when the dashboard
 * shares the control plane's origin, else from the `csrf_token` field of
 * `/auth/me`, `/auth/verify` and `/auth/mfa/verify` (remembered by ./auth.ts),
 * or `GET /auth/csrf` (`primeCsrfToken`). Without a session (lab mode, signed
 * out) there is no token and no header is sent.
 */
import { env } from '$env/dynamic/public';

export const CSRF_HEADER = 'x-csrf-token';
const COOKIE_NAMES = ['__Host-fp_csrf', 'fp_csrf'];

let cached: string | null = null;

function fromCookie(): string | null {
	if (typeof document === 'undefined') return null;
	for (const part of document.cookie.split(';')) {
		const [name, ...rest] = part.trim().split('=');
		if (COOKIE_NAMES.includes(name) && rest.length) return decodeURIComponent(rest.join('='));
	}
	return null;
}

/** Fetch the session's token from the control plane (cross-origin dashboards). */
export async function primeCsrfToken(): Promise<void> {
	const base = (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
	if (!base || fromCookie()) return;
	try {
		const res = await fetch(`${base}/auth/csrf`, {
			signal: AbortSignal.timeout(2500),
			credentials: 'include',
			headers: { accept: 'application/json' }
		});
		if (!res.ok) return;
		const body = (await res.json()) as { token?: unknown };
		cached = typeof body.token === 'string' ? body.token : null;
	} catch {
		/* unreachable control plane: mutations fall back like every other call */
	}
}

/** Headers to spread into a fetch: the token for mutating methods, else `{}`. */
export function csrfHeaders(method = 'POST'): Record<string, string> {
	if (['GET', 'HEAD', 'OPTIONS'].includes(method.toUpperCase())) return {};
	const token = fromCookie() ?? cached;
	return token ? { [CSRF_HEADER]: token } : {};
}

/** Set or forget the cached token (tests; after sign-in or sign-out). */
export function setCsrfToken(token: string | null): void {
	cached = token;
}
