/**
 * Onboarding wizard state: which step to show, derived from what already
 * exists on the control plane plus the step the user last reached (kept in
 * localStorage per user, so a reload resumes where they left off).
 *
 * The server state always wins over the saved step: nobody lands on "API
 * key" without a site, and a finished step is never shown as open again.
 */

import { labelMap } from '$lib/i18n/translate';

// The org comes from sign-up step 2 (/signup/company); the wizard starts at the site.
export const STEPS = ['site', 'key', 'install', 'wait', 'plan'] as const;
export type Step = (typeof STEPS)[number];

export const STEP_LABEL = labelMap<Step>({
	site: 'onb.step.site',
	key: 'onb.step.key',
	install: 'onb.step.install',
	wait: 'onb.step.wait',
	plan: 'onb.step.plan'
});

export interface ServerState {
	orgId: string | null;
	siteId: string | null;
	keyCount: number;
}

export interface Saved {
	userId: string;
	orgId: string | null;
	siteId: string | null;
	step: Step;
}

export const ONBOARDING_STORAGE_KEY = 'fencepost.onboarding';

export function isStep(value: unknown): value is Step {
	return typeof value === 'string' && (STEPS as readonly string[]).includes(value);
}

/**
 * The step to show. `saved` only matters once org, site and a key exist;
 * `returned` is set when Checkout sent the user back (`?status=cancelled`),
 * which lands on the plan step whatever this browser remembered.
 */
export function resolveStep(server: ServerState, saved: Step | null, returned = false): Step {
	if (!server.orgId || !server.siteId) return 'site';
	if (server.keyCount === 0) return 'key';
	if (returned) return 'plan';
	if (saved === 'key' || saved === 'install' || saved === 'wait' || saved === 'plan') return saved;
	return 'install';
}

/** Steps before `step` are done; used for the progress list. */
export function stepState(step: Step, current: Step): 'done' | 'current' | 'todo' {
	const a = STEPS.indexOf(step);
	const b = STEPS.indexOf(current);
	return a < b ? 'done' : a === b ? 'current' : 'todo';
}

/** Pick the org to onboard: the remembered one, else the first the user can manage. */
export function pickOrg<T extends { id: string; role: string }>(
	orgs: T[],
	rememberedId: string | null
): T | null {
	const remembered = orgs.find((o) => o.id === rememberedId);
	if (remembered) return remembered;
	return orgs.find((o) => o.role === 'owner' || o.role === 'admin') ?? orgs[0] ?? null;
}

/** "https://www.Example.com/path" → "www.example.com"; '' when nothing usable is left. */
export function normalizeDomain(raw: string): string {
	let d = raw.trim().toLowerCase();
	d = d.replace(/^[a-z][a-z0-9+.-]*:\/\//, '');
	d = d.split('/')[0].split('?')[0].split('#')[0];
	d = d.replace(/:\d+$/, '').replace(/\.$/, '');
	return /^[a-z0-9.-]+$/.test(d) && d.includes('.') ? d : '';
}

/** The SDK has reported in for this site (demo payloads never count). */
export function firstEventSeen(status: {
	heartbeat: string;
	lastSeen: string | null;
	demo?: boolean;
}): boolean {
	return !status.demo && status.lastSeen !== null && status.heartbeat !== 'never';
}

function storage(): Storage | null {
	try {
		return typeof localStorage === 'undefined' ? null : localStorage;
	} catch {
		return null;
	}
}

/** The saved progress for this user, or null (other user, nothing saved, storage blocked). */
export function loadSaved(userId: string, store: Storage | null = storage()): Saved | null {
	try {
		const raw = store?.getItem(ONBOARDING_STORAGE_KEY);
		if (!raw) return null;
		const v = JSON.parse(raw) as Partial<Saved>;
		if (v.userId !== userId || !isStep(v.step)) return null;
		return {
			userId,
			orgId: typeof v.orgId === 'string' ? v.orgId : null,
			siteId: typeof v.siteId === 'string' ? v.siteId : null,
			step: v.step
		};
	} catch {
		return null;
	}
}

export function save(saved: Saved, store: Storage | null = storage()): void {
	try {
		store?.setItem(ONBOARDING_STORAGE_KEY, JSON.stringify(saved));
	} catch {
		/* storage unavailable: progress lasts for this tab only */
	}
}

export function clearSaved(store: Storage | null = storage()): void {
	try {
		store?.removeItem(ONBOARDING_STORAGE_KEY);
	} catch {
		/* nothing to clear */
	}
}
