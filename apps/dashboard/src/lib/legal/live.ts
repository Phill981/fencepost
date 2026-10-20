/**
 * Legal texts as the control plane stores them (admin panel → `legal_documents`).
 *
 * The bundled texts (`./imprint.ts`, `./terms.ts`, `./privacy.ts`) are the
 * first published version and the fallback: the control plane seeds its table
 * from `seedDocuments()` (written to apps/control/src/fencepost_control/
 * legal_seed.json, kept in sync by live.test.ts), and the website renders the
 * bundled text at build time, then swaps in the latest published version from
 * `GET /public/legal/{document}` once the page runs. Stored bodies carry
 * `{{key}}` placeholders for the company profile (`COMPANY` keys), filled by
 * `fillCompany` with the stored profile over `COMPANY`.
 */
import { COMPANY, type Company } from './company';
import { imprint } from './imprint';
import { privacy } from './privacy';
import { terms } from './terms';
import type { Lang, LegalDoc, LegalPageContent } from './types';

export type LegalSlug = LegalPageContent['slug'];
export const LEGAL_SLUGS: LegalSlug[] = ['imprint', 'terms', 'privacy'];
export const LEGAL_LANGS: Lang[] = ['de', 'en'];

/** The version the bundled texts are published as (control plane: services/legal.py). */
export const SEED_VERSION = '2026-10-20';

export const COMPANY_KEYS = Object.keys(COMPANY) as (keyof Company)[];

/** Every company field as its `{{key}}` placeholder. */
const TOKENS = Object.fromEntries(COMPANY_KEYS.map((k) => [k, `{{${k}}}`])) as unknown as Company;

const BUILDERS: Record<LegalSlug, (c: Company) => LegalPageContent> = { imprint, terms, privacy };

/** The bundled texts with placeholders: what the control plane seeds. */
export function seedDocuments(): Record<LegalSlug, Record<Lang, LegalDoc>> {
	return Object.fromEntries(
		LEGAL_SLUGS.map((slug) => [slug, BUILDERS[slug](TOKENS).docs])
	) as Record<LegalSlug, Record<Lang, LegalDoc>>;
}

export type CompanyProfile = Partial<Record<keyof Company, string>>;

/** The stored profile over the bundled `COMPANY` (empty values fall back). */
export function mergeCompany(profile: CompanyProfile | null | undefined): Company {
	const out: Record<string, string> = { ...COMPANY };
	for (const k of COMPANY_KEYS) {
		const v = profile?.[k];
		if (typeof v === 'string' && v.trim()) out[k] = v;
	}
	return out as unknown as Company;
}

function fill(text: string, c: Company): string {
	return text.replace(/\{\{(\w+)\}\}/g, (m, key: string) =>
		key in c ? (c as unknown as Record<string, string>)[key] : m
	);
}

/** A stored body with its `{{key}}` placeholders replaced. */
export function fillCompany(doc: LegalDoc, c: Company): LegalDoc {
	return {
		title: fill(doc.title, c),
		lead: fill(doc.lead, c),
		sections: doc.sections.map((s) => ({
			id: s.id,
			heading: fill(s.heading, c),
			blocks: s.blocks.map((b) => {
				if (b.type === 'list') return { type: 'list', items: b.items.map((i) => fill(i, c)) };
				if (b.type === 'rows')
					return {
						type: 'rows',
						rows: b.rows.map(([l, v]) => [fill(l, c), fill(v, c)] as [string, string])
					};
				return { type: b.type, text: fill(b.text, c) };
			})
		}))
	};
}

/** True when `value` has the `LegalDoc` shape (a stored body from the network). */
export function isLegalDoc(value: unknown): value is LegalDoc {
	if (!value || typeof value !== 'object') return false;
	const d = value as Record<string, unknown>;
	if (typeof d.title !== 'string' || typeof d.lead !== 'string' || !Array.isArray(d.sections)) {
		return false;
	}
	return d.sections.every((s) => {
		if (!s || typeof s !== 'object') return false;
		const sec = s as Record<string, unknown>;
		if (typeof sec.id !== 'string' || typeof sec.heading !== 'string') return false;
		if (!Array.isArray(sec.blocks)) return false;
		return sec.blocks.every((b) => {
			const blk = (b ?? {}) as Record<string, unknown>;
			if (blk.type === 'p' || blk.type === 'note') return typeof blk.text === 'string';
			if (blk.type === 'list') {
				return Array.isArray(blk.items) && blk.items.every((i) => typeof i === 'string');
			}
			if (blk.type === 'rows') {
				return (
					Array.isArray(blk.rows) &&
					blk.rows.every(
						(r) =>
							Array.isArray(r) &&
							r.length === 2 &&
							typeof r[0] === 'string' &&
							typeof r[1] === 'string'
					)
				);
			}
			return false;
		});
	});
}

/** A page with the given docs in place of the bundled ones (nav and sources stay). */
export function withDocs(content: LegalPageContent, docs: Partial<Record<Lang, LegalDoc>>) {
	return { ...content, docs: { ...content.docs, ...docs } };
}
