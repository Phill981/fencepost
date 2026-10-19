/**
 * Tour state: whether it runs, which step, and whether it is a replay (a
 * replay is never recorded). Auto-start rules and the caches: ./persist.ts.
 */
import { auth } from '$lib/api/auth';
import { session } from '$lib/auth/session.svelte';
import {
	cacheDone,
	cachedDone,
	clearProgress,
	loadProgress,
	saveProgress,
	shouldAutoStart
} from './persist';

export type TourEnd = 'done' | 'dismissed';

export const tour = $state({
	active: false,
	index: 0,
	replay: false
});

export function startTour(opts: { replay?: boolean; index?: number } = {}): void {
	tour.replay = opts.replay ?? false;
	tour.index = opts.index ?? 0;
	tour.active = true;
	saveProgress({ userId: session.me?.id ?? null, index: tour.index, replay: tour.replay });
}

export function goToStep(index: number): void {
	tour.index = index;
	saveProgress({ userId: session.me?.id ?? null, index, replay: tour.replay });
}

/**
 * Finish or dismiss: the first run is remembered on the account (and cached
 * here in case that call fails); a replay leaves everything as it was.
 */
export async function endTour(reason: TourEnd): Promise<void> {
	const replay = tour.replay;
	tour.active = false;
	clearProgress();
	if (replay) return;
	const me = session.me;
	if (!me) return;
	cacheDone(me.id);
	if (session.mode !== 'session') return;
	try {
		const { tour_completed_at } = await auth.tour(reason);
		if (session.me?.id === me.id) session.me.tour_completed_at = tour_completed_at;
	} catch {
		/* the cache keeps it from reappearing in this browser; /auth/me decides next time */
	}
}

/** Resume a tour interrupted by a reload, or start the first-login one. */
export function autoStart(path: string): boolean {
	const me = session.me;
	const saved = loadProgress(me?.id ?? null);
	if (saved) {
		startTour({ replay: saved.replay, index: saved.index });
		return true;
	}
	if (
		!shouldAutoStart({ mode: session.mode, me, path, cachedDone: me ? cachedDone(me.id) : false })
	)
		return false;
	startTour();
	return true;
}
