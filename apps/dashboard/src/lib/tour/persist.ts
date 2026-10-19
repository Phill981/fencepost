/**
 * The pure half of the tour state: when it starts on its own, the per-user
 * "done" cache in localStorage and the step saved in sessionStorage for a
 * reload mid-tour. The control plane (`users.tour_completed_at`, `/auth/me`)
 * stays the authority; the caches only stop a tour from reappearing while a
 * call is on its way or has failed.
 */
import type { Me } from '$lib/api/auth';
import { TOUR_STEPS } from './steps';

export const TOUR_DONE_KEY = 'fencepost.tour.done';
export const TOUR_PROGRESS_KEY = 'fencepost.tour.progress';

export interface AutoStartInput {
	mode: 'mock' | 'open' | 'session' | null;
	me: Pick<Me, 'id' | 'tour_completed_at'> | null;
	/** pathname + search of the current page. */
	path: string;
	cachedDone: boolean;
}

/** A Checkout or portal return (`/billing?status=…`, `?checkout=`) shows a banner first. */
export function isReturnPath(path: string): boolean {
	const q = path.indexOf('?');
	if (q === -1) return false;
	const params = new URLSearchParams(path.slice(q));
	return params.has('status') || params.has('checkout');
}

export function shouldAutoStart({ mode, me, path, cachedDone }: AutoStartInput): boolean {
	if (mode !== 'session' || !me) return false;
	// undefined: an older control plane without the field cannot remember a
	// finished tour, so it is never forced on anyone.
	if (me.tour_completed_at !== null) return false;
	if (cachedDone) return false;
	return !isReturnPath(path);
}

function local(): Storage | null {
	try {
		return typeof localStorage === 'undefined' ? null : localStorage;
	} catch {
		return null;
	}
}

function sessionStore(): Storage | null {
	try {
		return typeof sessionStorage === 'undefined' ? null : sessionStorage;
	} catch {
		return null;
	}
}

export function cachedDone(userId: string, store: Storage | null = local()): boolean {
	try {
		const raw = store?.getItem(TOUR_DONE_KEY);
		if (!raw) return false;
		return (JSON.parse(raw) as string[]).includes(userId);
	} catch {
		return false;
	}
}

export function cacheDone(userId: string, store: Storage | null = local()): void {
	try {
		const raw = store?.getItem(TOUR_DONE_KEY);
		const ids = raw ? (JSON.parse(raw) as string[]) : [];
		if (!ids.includes(userId)) ids.push(userId);
		store?.setItem(TOUR_DONE_KEY, JSON.stringify(ids.slice(-20)));
	} catch {
		/* storage unavailable: the control plane remembers it */
	}
}

export interface Progress {
	userId: string | null;
	index: number;
	replay: boolean;
}

export function loadProgress(
	userId: string | null,
	store: Storage | null = sessionStore()
): Progress | null {
	try {
		const raw = store?.getItem(TOUR_PROGRESS_KEY);
		if (!raw) return null;
		const v = JSON.parse(raw) as Partial<Progress>;
		if ((v.userId ?? null) !== userId) return null;
		if (typeof v.index !== 'number' || v.index < 0 || v.index >= TOUR_STEPS.length) return null;
		return { userId, index: v.index, replay: v.replay === true };
	} catch {
		return null;
	}
}

export function saveProgress(p: Progress, store: Storage | null = sessionStore()): void {
	try {
		store?.setItem(TOUR_PROGRESS_KEY, JSON.stringify(p));
	} catch {
		/* a reload starts the tour over */
	}
}

export function clearProgress(store: Storage | null = sessionStore()): void {
	try {
		store?.removeItem(TOUR_PROGRESS_KEY);
	} catch {
		/* nothing to clear */
	}
}
