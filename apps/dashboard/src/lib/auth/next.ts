/**
 * Where to land after sign-in. Mirrors `safe_next` in
 * apps/control services/accounts.py: only same-origin relative paths survive,
 * everything else becomes the default. The control plane sanitises too; this
 * copy guards `?next=` read straight from the address bar.
 */

export const DEFAULT_NEXT = '/overview';

// Landing on one of these after sign-in would loop back into the auth flow...
const AUTH_PATHS = ['/login', '/signup'];
// ...except sign-up's company step, where a new account continues.
const ALLOWED_AUTH_PATHS = ['/signup/company'];
const MAX_NEXT = 2000;

export function safeNext(raw: string | null | undefined): string {
	if (!raw || raw.length > MAX_NEXT) return DEFAULT_NEXT;
	if (!raw.startsWith('/') || raw.startsWith('//')) return DEFAULT_NEXT;
	// Browsers read "/\host" as "//host" and drop tabs/newlines while parsing.
	for (const ch of raw) {
		const code = ch.codePointAt(0) ?? 0;
		if (ch === '\\' || code <= 0x20 || code === 0x7f) return DEFAULT_NEXT;
	}
	const path = raw.split('?')[0].split('#')[0].replace(/\/+$/, '');
	if (ALLOWED_AUTH_PATHS.includes(path)) return raw;
	if (AUTH_PATHS.some((p) => path === p || path.startsWith(p + '/'))) return DEFAULT_NEXT;
	return raw;
}

/** `/login?next=<path>` for the page the visitor tried to open. */
export function loginHref(pathWithSearch: string): string {
	const next = safeNext(pathWithSearch);
	return next === DEFAULT_NEXT ? '/login' : `/login?next=${encodeURIComponent(next)}`;
}
