/**
 * The published legal texts and company profile from the control plane's
 * public endpoints (`GET /public/legal/{document}?locale=`, `GET
 * /public/company`). Every failure — no control plane configured, offline,
 * an odd answer — returns null: the caller keeps the bundled text.
 */
import { env } from '$env/dynamic/public';
import { isLegalDoc, type CompanyProfile, type LegalSlug } from './live';
import type { Lang, LegalDoc } from './types';

const TIMEOUT_MS = 4000;

function base(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

async function getJson(path: string): Promise<unknown> {
	if (!base()) return null;
	try {
		const res = await fetch(`${base()}${path}`, {
			signal: AbortSignal.timeout(TIMEOUT_MS),
			headers: { accept: 'application/json' }
		});
		return res.ok ? await res.json() : null;
	} catch {
		return null;
	}
}

export interface LiveDoc {
	version: string;
	effectiveAt: string | null;
	doc: LegalDoc;
}

export async function fetchLegal(slug: LegalSlug, lang: Lang): Promise<LiveDoc | null> {
	const body = (await getJson(`/public/legal/${slug}?locale=${lang}`)) as {
		version?: unknown;
		effective_at?: unknown;
		body?: unknown;
	} | null;
	if (!body || typeof body.version !== 'string' || !isLegalDoc(body.body)) return null;
	return {
		version: body.version,
		effectiveAt: typeof body.effective_at === 'string' ? body.effective_at : null,
		doc: body.body
	};
}

export async function fetchCompany(): Promise<CompanyProfile | null> {
	const body = (await getJson('/public/company')) as { company?: unknown } | null;
	const c = body?.company;
	if (!c || typeof c !== 'object') return null;
	const out: CompanyProfile = {};
	for (const [k, v] of Object.entries(c))
		if (typeof v === 'string') (out as Record<string, string>)[k] = v;
	return out;
}
