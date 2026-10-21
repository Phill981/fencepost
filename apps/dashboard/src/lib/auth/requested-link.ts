/**
 * Which address this browser asked a sign-in link for. The link page redeems
 * such a link at once; any other link (sent by someone else, opened on another
 * device) first asks whether to continue as that address, so a forwarded link
 * cannot sign anyone into a foreign account unnoticed (login CSRF).
 */
const KEY = 'fp_link_requested';
/** A little longer than a link lives (15 minutes). */
const MAX_AGE_MS = 20 * 60 * 1000;

type Stored = { email: string; at: number };

function storage(): Storage | null {
	try {
		return typeof localStorage === 'undefined' ? null : localStorage;
	} catch {
		return null;
	}
}

export function rememberLinkRequest(email: string, now = Date.now(), store = storage()): void {
	try {
		store?.setItem(KEY, JSON.stringify({ email: email.trim().toLowerCase(), at: now }));
	} catch {
		/* private mode: the link page asks instead */
	}
}

export function requestedHere(email: string, now = Date.now(), store = storage()): boolean {
	try {
		const raw = store?.getItem(KEY);
		if (!raw) return false;
		const stored = JSON.parse(raw) as Stored;
		return (
			typeof stored?.email === 'string' &&
			stored.email === email.trim().toLowerCase() &&
			now - stored.at >= 0 &&
			now - stored.at < MAX_AGE_MS
		);
	} catch {
		return false;
	}
}

export function forgetLinkRequest(store = storage()): void {
	try {
		store?.removeItem(KEY);
	} catch {
		/* nothing stored */
	}
}
