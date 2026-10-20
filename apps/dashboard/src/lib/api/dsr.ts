/**
 * Data-subject requests: find and delete analytics rows by IP prefix
 * (apps/control services/dsr.py). Owners call `/api/v1/orgs/{id}/ip-prefix/*`,
 * the admin panel `/admin/v1/orgs/{id}/ip-prefix/*`; both answer the same shapes.
 * Only the /24 (IPv4) or /48 (IPv6) network is ever stored, so that is all a
 * request can match.
 */
import { call } from './request';

export type TableCount = number | 'absent';

export interface DsrSite {
	site_id: string;
	name: string;
	region: string;
	/** `not_configured`: this region has no analytics store; nothing was searched. */
	store: 'configured' | 'not_configured';
	events?: number;
	crawl_ledger?: TableCount;
	features?: TableCount;
	first_seen?: string | null;
	last_seen?: string | null;
}

export interface DsrTotals {
	events: number;
	crawl_ledger: number;
	features: number;
}

export interface DsrSearch {
	prefix: string;
	sites: DsrSite[];
	totals: DsrTotals;
	stores_configured: boolean;
	unsearched_sites: string[];
	confirm_token: string;
	expires_in: number;
	/** What to type to confirm the deletion: the normalised prefix. */
	confirm_text: string;
}

export interface DsrReceipt {
	format: string;
	receipt_id: string;
	org_id: string;
	org_name: string;
	scope: 'site' | 'org';
	prefix: string;
	requested_by: string;
	deleted_at: string;
	sites: DsrSite[];
	totals: DsrTotals;
	stores_configured: boolean;
	unsearched_sites: string[];
	not_covered: string[];
}

export interface DsrBody {
	prefix: string;
	site_id?: string | null;
	confirm?: string;
	confirm_text?: string;
}

export interface DsrApi {
	search(body: DsrBody): Promise<DsrSearch>;
	remove(body: DsrBody): Promise<DsrReceipt>;
}

const enc = encodeURIComponent;

/** The owner's own org (Settings). */
export function ownerDsrApi(orgId: string): DsrApi {
	const base = `/orgs/${enc(orgId)}/ip-prefix`;
	return {
		search: (body) => call<DsrSearch>('POST', `${base}/search`, body, { site: false }),
		remove: (body) => call<DsrReceipt>('POST', `${base}/delete`, body, { site: false })
	};
}

/** Quick client-side check; the control plane normalises and decides. */
export function looksLikeIp(text: string): boolean {
	const v = text.trim();
	if (!v) return false;
	return /^[0-9.]+(\/\d{1,2})?$/.test(v) || /^[0-9a-fA-F:.]+(\/\d{1,3})?$/.test(v);
}

/** Rows a deletion would remove (tables a store lacks count as none). */
export function rowsFound(totals: DsrTotals): number {
	return totals.events + totals.crawl_ledger + totals.features;
}

export function confirmMatches(typed: string, expected: string): boolean {
	return typed.trim().toLowerCase() === expected.trim().toLowerCase() && expected !== '';
}

export function receiptFilename(r: DsrReceipt): string {
	return `fencepost-deletion-${r.receipt_id}-${r.deleted_at.slice(0, 10)}.json`;
}
