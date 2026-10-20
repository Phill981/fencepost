/**
 * The admin shell's state: the session status, and whether a call was just
 * refused for a stale second factor (the shell then asks for a code and
 * reloads the page).
 */
import { AdminError, type AdminSession } from './api';

export const adminState = $state({
	session: null as AdminSession | null,
	/** Set by `load` on a `mfa_required` refusal; the shell shows the step-up form. */
	stepUp: false,
	/** Bumped after a successful step-up or an action: pages reload their data. */
	tick: 0
});

/** Run a page's request; a stale second factor switches the shell to the step-up form. */
export async function load<T>(p: Promise<T>): Promise<T> {
	try {
		return await p;
	} catch (e) {
		if (e instanceof AdminError && e.code === 'mfa_required') adminState.stepUp = true;
		throw e;
	}
}

export function reload(): void {
	adminState.tick++;
}
