/**
 * Request flags: mark sampled requests in the traffic view for later review.
 *
 * Flags are analyst state, not detection state — they live client-side
 * (localStorage) so the sim lab works without a control-plane migration.
 * Each flag stores a snapshot of the request, so the Flagged page can show
 * entries even after they rotate out of the sampled traffic window.
 */
import { browser } from '$app/environment';
import type { TrafficEntry } from './types';

export const FLAG_COLORS = ['red', 'amber', 'blue', 'green'] as const;
export type FlagColor = (typeof FLAG_COLORS)[number];

/** Semantic meaning per color — shown in tooltips and the Flagged page. */
export const FLAG_LABELS: Record<FlagColor, string> = {
	red: 'Suspicious',
	amber: 'Follow up',
	blue: 'Interesting',
	green: 'Cleared'
};

export const FLAG_CSS: Record<FlagColor, string> = {
	red: '#d64541',
	amber: '#d6a141',
	blue: '#4178d6',
	green: '#3aa36a'
};

export interface FlaggedRequest {
	entry: TrafficEntry;
	color: FlagColor;
	note: string;
	flaggedAt: string;
	siteId: string;
}

const STORAGE_KEY = 'fencepost.flags.v1';

function load(): Record<string, FlaggedRequest> {
	if (!browser) return {};
	try {
		return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}');
	} catch {
		return {};
	}
}

/** Keyed by request id. */
export const flags = $state<Record<string, FlaggedRequest>>(load());

function persist() {
	if (!browser) return;
	try {
		localStorage.setItem(STORAGE_KEY, JSON.stringify(flags));
	} catch {
		/* Private mode / storage full: flags still work for this session. */
	}
}

export function flagOf(id: string): FlagColor | null {
	return flags[id]?.color ?? null;
}

export function setFlag(entry: TrafficEntry, color: FlagColor, siteId: string) {
	const existing = flags[entry.id];
	flags[entry.id] = {
		entry,
		color,
		note: existing?.note ?? '',
		// One-shot timestamp, not reactive state — a plain Date is fine here.
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		flaggedAt: existing?.flaggedAt ?? new Date().toISOString(),
		siteId
	};
	persist();
}

export function clearFlag(id: string) {
	delete flags[id];
	persist();
}

export function setNote(id: string, note: string) {
	if (!flags[id]) return;
	flags[id].note = note;
	persist();
}

/** Row click in the table: cycle none → red → amber → blue → green → none. */
export function cycleFlag(entry: TrafficEntry, siteId: string) {
	const current = flagOf(entry.id);
	if (current === null) return setFlag(entry, FLAG_COLORS[0], siteId);
	const next = FLAG_COLORS.indexOf(current) + 1;
	if (next >= FLAG_COLORS.length) return clearFlag(entry.id);
	setFlag(entry, FLAG_COLORS[next], siteId);
}

export function flaggedList(): FlaggedRequest[] {
	return Object.values(flags).sort((a, b) => b.flaggedAt.localeCompare(a.flaggedAt));
}
