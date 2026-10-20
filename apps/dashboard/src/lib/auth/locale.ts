/**
 * The language choice, kept on the account when someone is signed in.
 *
 * Signed out, the choice lives in localStorage only (`setLocale`). Signed in,
 * it is also stored as `users.locale` (`PATCH /auth/me`), which decides the
 * language of every email; at sign-in the stored value wins over the browser.
 * `null` on the account means "follow the browser"; `auth.me()` applies a set one.
 */
import { auth } from '$lib/api/auth';
import { setLocale, type Locale } from '$lib/i18n/locale.svelte';
import { session } from './session.svelte';

/** A language picked in a switch: applied at once, saved on the account when signed in. */
export async function chooseLocale(l: Locale): Promise<void> {
	setLocale(l);
	const me = session.me;
	if (!me || me.locale === l) return;
	try {
		const updated = await auth.setLocale(l);
		if (session.me?.id === updated.id) session.me.locale = updated.locale ?? l;
	} catch {
		/* offline or refused: the choice still holds for this browser */
	}
}
