/**
 * Saved Traffic views: per-site named filter sets (`/api/v1/saved-filters`).
 *
 * The control plane stores a validated, canonical query string per view. With
 * no control plane configured (standalone demo) views live in localStorage,
 * keyed by site, so the feature still works. Server errors (duplicate name,
 * the 50-per-site cap, an invalid filter) are thrown with the server's message
 * so the screen can show them; they never fall back silently.
 */
import { serverErrorText } from '$lib/i18n/server';
import { t } from '$lib/i18n/translate';
import { env } from '$env/dynamic/public';
import { csrfHeaders } from './csrf';
import { selectedSite, withSite } from './site';

export const NAME_MAX = 60;
export const PER_SITE_MAX = 50;

/** Keys a view may carry (mirrors services/saved_filters.FILTER_KEYS). */
export const VIEW_KEYS = [
	'family',
	'verdict',
	'cls',
	'route',
	'country',
	'asn',
	'q',
	'from',
	'to',
	'score_min',
	'score_max',
	// No 'flag': review flags are per-browser, a shared view must not depend on them.
	'sort',
	'dir'
] as const;

export interface SavedView {
	id: string;
	name: string;
	query: string;
	createdBy?: string | null;
	createdAt?: string;
}

export class SavedViewError extends Error {}

/** Only known keys, in canonical order, empty values dropped. */
export function canonicalViewQuery(query: string): string {
	const src = new URLSearchParams(query.replace(/^\?/, ''));
	const out = new URLSearchParams();
	for (const key of VIEW_KEYS) {
		const v = src.get(key)?.trim();
		if (v) out.set(key, v);
	}
	return out.toString();
}

export function validateName(name: string): string {
	const cleaned = name.split(/\s+/).filter(Boolean).join(' ');
	if (!cleaned) throw new SavedViewError(t('traffic.viewNameMissing'));
	if (cleaned.length > NAME_MAX)
		throw new SavedViewError(t('traffic.viewNameLong', { n: NAME_MAX }));
	return cleaned;
}

/* --- local (demo) store ---------------------------------------------------- */

const STORAGE_PREFIX = 'fencepost.savedViews.';

function storage(): Storage | null {
	try {
		return typeof localStorage === 'undefined' ? null : localStorage;
	} catch {
		return null;
	}
}

const memory = new Map<string, SavedView[]>();

function localKey(): string {
	return STORAGE_PREFIX + (selectedSite() ?? 'default');
}

function readLocal(): SavedView[] {
	const key = localKey();
	try {
		const s = storage();
		if (s) {
			const raw = s.getItem(key);
			return raw ? (JSON.parse(raw) as SavedView[]) : [];
		}
	} catch {
		/* unreadable: fall through to memory */
	}
	return memory.get(key) ?? [];
}

function writeLocal(views: SavedView[]): void {
	const key = localKey();
	memory.set(key, views);
	try {
		storage()?.setItem(key, JSON.stringify(views));
	} catch {
		/* storage unavailable: views last for this tab */
	}
}

const byName = (a: SavedView, b: SavedView) =>
	a.name.toLowerCase().localeCompare(b.name.toLowerCase()) || a.id.localeCompare(b.id);

const local = {
	list: (): SavedView[] => readLocal().slice().sort(byName),
	create(name: string, query: string): SavedView {
		const views = readLocal();
		const cleaned = validateName(name);
		if (views.length >= PER_SITE_MAX)
			throw new SavedViewError(t('traffic.viewsMax', { n: PER_SITE_MAX }));
		if (views.some((v) => v.name.toLowerCase() === cleaned.toLowerCase()))
			throw new SavedViewError(t('traffic.viewExists', { name: cleaned }));
		const view: SavedView = {
			id: `svf_local_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
			name: cleaned,
			query: canonicalViewQuery(query),
			createdAt: new Date().toISOString()
		};
		writeLocal([...views, view]);
		return view;
	},
	remove(id: string): void {
		writeLocal(readLocal().filter((v) => v.id !== id));
	}
};

/* --- control plane --------------------------------------------------------- */

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

async function call(method: string, path: string, body?: unknown): Promise<Response> {
	const res = await fetch(`${baseUrl()}/api/v1${withSite(path)}`, {
		method,
		signal: AbortSignal.timeout(4000),
		credentials: 'include',
		headers: {
			accept: 'application/json',
			...(body ? { 'content-type': 'application/json' } : {}),
			...csrfHeaders(method)
		},
		body: body ? JSON.stringify(body) : undefined
	});
	if (!res.ok) {
		let detail = t('common.answered', { status: String(res.status) });
		try {
			const j = await res.json();
			if (typeof j?.detail === 'string') detail = j.detail;
			detail = serverErrorText(j) ?? detail;
		} catch {
			/* not JSON */
		}
		throw new SavedViewError(detail);
	}
	return res;
}

export const savedFiltersApi = {
	async list(): Promise<SavedView[]> {
		if (!baseUrl()) return local.list();
		try {
			return (await (await call('GET', '/saved-filters')).json()) as SavedView[];
		} catch {
			return []; // listing is best effort; the dropdown just stays empty
		}
	},
	async create(name: string, query: string): Promise<SavedView> {
		const cleaned = validateName(name);
		if (!baseUrl()) return local.create(cleaned, query);
		const res = await call('POST', '/saved-filters', {
			name: cleaned,
			query: canonicalViewQuery(query)
		});
		return (await res.json()) as SavedView;
	},
	async remove(id: string): Promise<void> {
		if (!baseUrl()) return local.remove(id);
		await call('DELETE', `/saved-filters/${encodeURIComponent(id)}`);
	}
};
