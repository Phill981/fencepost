/**
 * Request flags: mark sampled requests in the traffic view for later review.
 *
 * Flags are analyst state, not detection state — they live client-side
 * (localStorage) so the sim lab works without a control-plane migration.
 * Each flag stores a snapshot of the request, so the Flagged page can show
 * entries even after they rotate out of the sampled traffic window.
 *
 * Besides the four built-in flags there are user-defined custom flags
 * ("groups"): a name plus a color, created through the New-flag modal and
 * filterable everywhere a built-in flag is.
 */
import { browser } from '$app/environment';
import { t } from '$lib/i18n/translate';
import type { TrafficEntry } from './types';

export interface FlagDef {
	id: string;
	label: string;
	css: string;
	builtin?: boolean;
}

/** Label follows the UI language (a getter, so existing reads stay reactive). */
function builtin(id: 'red' | 'amber' | 'blue' | 'green', css: string): FlagDef {
	return {
		id,
		css,
		builtin: true,
		get label() {
			return t(`flag.${id}`);
		}
	};
}

/** Built-in flags; their ids double as the stored value on a request. */
export const BUILTIN_FLAGS: FlagDef[] = [
	builtin('red', '#d64541'),
	builtin('amber', '#d6a141'),
	builtin('blue', '#4178d6'),
	builtin('green', '#3aa36a')
];

/** Palette offered when creating a custom flag. */
export const CUSTOM_FLAG_PALETTE = [
	'#8a4fd3',
	'#2aa8a0',
	'#d64f9e',
	'#e07b2f',
	'#5a6acf',
	'#7a8494'
] as const;

export interface FlaggedRequest {
	entry: TrafficEntry;
	/** Flag id — a BUILTIN_FLAGS id or a custom flag id. (Named `color` for
	 *  backward compatibility with already-persisted flags.) */
	color: string;
	note: string;
	flaggedAt: string;
	siteId: string;
}

const STORAGE_KEY = 'fencepost.flags.v1';
const DEFS_KEY = 'fencepost.flagdefs.v1';

function load<T>(key: string, fallback: T): T {
	if (!browser) return fallback;
	try {
		return JSON.parse(localStorage.getItem(key) ?? '') ?? fallback;
	} catch {
		return fallback;
	}
}

/** Flags keyed by request id. */
export const flags = $state<Record<string, FlaggedRequest>>(load(STORAGE_KEY, {}));
/** User-defined flag groups. */
export const customFlags = $state<FlagDef[]>(load(DEFS_KEY, []));

/** "New custom flag" modal state — one modal instance lives in the app layout. */
export const flagUi = $state<{ pendingEntry: TrafficEntry | null }>({ pendingEntry: null });

function persist() {
	if (!browser) return;
	try {
		localStorage.setItem(STORAGE_KEY, JSON.stringify(flags));
		localStorage.setItem(DEFS_KEY, JSON.stringify(customFlags));
	} catch {
		/* Private mode / storage full: flags still work for this session. */
	}
}

export function allFlags(): FlagDef[] {
	return [...BUILTIN_FLAGS, ...customFlags];
}

/** Resolve a flag id; unknown ids (e.g. deleted defs) degrade to a gray chip. */
export function flagDef(id: string): FlagDef {
	return allFlags().find((d) => d.id === id) ?? { id, label: id, css: '#7a8494' };
}

export function addCustomFlag(label: string, css: string): FlagDef {
	const def: FlagDef = {
		id: `c_${Math.random().toString(36).slice(2, 10)}`,
		label: label.trim(),
		css
	};
	customFlags.push(def);
	persist();
	return def;
}

export function flagOf(id: string): string | null {
	return flags[id]?.color ?? null;
}

export function setFlag(entry: TrafficEntry, flagId: string, siteId: string) {
	const existing = flags[entry.id];
	flags[entry.id] = {
		entry,
		color: flagId,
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

export function openNewFlagModal(entry: TrafficEntry) {
	flagUi.pendingEntry = entry;
}

export function closeNewFlagModal() {
	flagUi.pendingEntry = null;
}

export function flaggedList(): FlaggedRequest[] {
	return Object.values(flags).sort((a, b) => b.flaggedAt.localeCompare(a.flaggedAt));
}
