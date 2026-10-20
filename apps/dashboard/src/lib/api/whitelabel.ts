/**
 * White-label branding + the agency client report.
 *
 * Self-contained like `./benchmarks.ts` (own control-plane helpers and demo
 * store). Branding is org-level; the org is that of the selected site, so the
 * GET/PUT carry `withSite`. Errors on save propagate (with the server's
 * per-field messages) — the form must not say "saved" when nothing changed.
 *
 * The client report is a server-rendered, printable HTML document
 * (`GET /api/v1/whitelabel/report?sites=…&range=…`) opened in a new tab. It is
 * authenticated and contains MORE than the public report (exact counts and
 * top routes) — it is the agency's own data. Without a control plane there is
 * no report (it never shows invented numbers), so `clientReportUrl` is null.
 *
 * The validators mirror apps/control services/whitelabel.py so the form can
 * flag problems before saving; the server stays the authority.
 */
import { planGateText, serverErrorText } from '$lib/i18n/server';
import { t } from '$lib/i18n/translate';
import { planAllows, planGateOf } from '$lib/plans';
import { parsePlanId } from '$lib/onboarding/plan';
import { env } from '$env/dynamic/public';
import { csrfHeaders } from './csrf';
import { withSite } from './site';

const TIMEOUT_MS = 10_000;

function baseUrl(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

export function hasControlPlane(): boolean {
	return baseUrl() !== '';
}

/* ------------------------------------------------------------------ */
/* Types — mirror services/whitelabel.py branding_out                  */
/* ------------------------------------------------------------------ */

export interface BrandingInput {
	displayName: string | null;
	logoUrl: string | null;
	accentColor: string | null;
	footerText: string | null;
	hideBadge: boolean;
}

export interface Contrast {
	color: string;
	onWhite: number;
	onDark: number;
	minimum: number;
	warnings: string[];
}

export interface Branding extends BrandingInput {
	orgName: string;
	plan: string;
	canHideBadge: boolean;
	effective: { displayName: string; accentColor: string; showBadge: boolean };
	contrast: Contrast;
	limits: { displayName: number; logoUrl: number; footerText: number };
	demo?: boolean;
}

export type ReportRange = '7d' | '30d';
export type FieldErrors = Partial<Record<keyof BrandingInput, string>>;

export class BrandingSaveError extends Error {
	constructor(
		message: string,
		readonly errors: FieldErrors = {}
	) {
		super(message);
	}
}

/* ------------------------------------------------------------------ */
/* Validation (mirrors the server)                                     */
/* ------------------------------------------------------------------ */

export const DEFAULT_ACCENT = '#2563eb';
export const DARK_BG = '#111827';
export const MIN_CONTRAST = 3;
export const LIMITS = { displayName: 80, logoUrl: 500, footerText: 140 };

const HEX = /^#(?:[0-9a-f]{3}|[0-9a-f]{6})$/i;
// eslint-disable-next-line no-control-regex
const CONTROL = /[\x00-\x1f\x7f]/;
const BAD_URL = /[\s"'<>\\`{}|^]/;

/** "#06C" → "#0066cc"; null when not a hex colour. */
export function normalizeHex(value: string): string | null {
	const v = value.trim();
	if (!HEX.test(v)) return null;
	const lower = v.toLowerCase();
	return lower.length === 4
		? '#' +
				lower
					.slice(1)
					.split('')
					.map((c) => c + c)
					.join('')
		: lower;
}

function luminance(hex: string): number {
	const lin = [1, 3, 5].map((i) => {
		const c = parseInt(hex.slice(i, i + 2), 16) / 255;
		return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
	});
	return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
}

/** WCAG 2 contrast ratio, rounded to 2 decimals like the server. */
export function contrastRatio(a: string, b: string): number {
	const na = normalizeHex(a);
	const nb = normalizeHex(b);
	if (!na || !nb) return 1;
	const [hi, lo] = [luminance(na), luminance(nb)].sort((x, y) => y - x);
	return Math.round(((hi + 0.05) / (lo + 0.05)) * 100) / 100;
}

export function validateLogoUrl(value: string): string | null {
	const v = value.trim();
	if (v.length > LIMITS.logoUrl) return t('wl.atMost', { n: LIMITS.logoUrl });
	if (BAD_URL.test(v) || CONTROL.test(v)) return t('wl.badChars');
	let url: URL;
	try {
		url = new URL(v);
	} catch {
		return t('wl.https');
	}
	if (url.protocol !== 'https:') return t('wl.https');
	if (!url.hostname || url.username || url.password) return t('wl.host');
	return null;
}

/** Client-side check of a branding draft; empty = no problems. */
export function validateBranding(b: BrandingInput, canHideBadge: boolean): FieldErrors {
	const errors: FieldErrors = {};
	const line = (v: string | null, max: number) => {
		if (!v || !v.trim()) return null;
		if (CONTROL.test(v)) return t('wl.singleLine');
		return v.trim().length > max ? t('wl.atMost', { n: max }) : null;
	};
	const dn = line(b.displayName, LIMITS.displayName);
	if (dn) errors.displayName = dn;
	const ft = line(b.footerText, LIMITS.footerText);
	if (ft) errors.footerText = ft;
	if (b.logoUrl && b.logoUrl.trim()) {
		const lu = validateLogoUrl(b.logoUrl);
		if (lu) errors.logoUrl = lu;
	}
	if (b.accentColor && b.accentColor.trim()) {
		const hex = normalizeHex(b.accentColor);
		if (!hex) errors.accentColor = t('wl.hex');
		else {
			const ratio = contrastRatio(hex, '#ffffff');
			if (ratio < MIN_CONTRAST)
				errors.accentColor = t('wl.tooLight', { ratio: String(ratio), min: String(MIN_CONTRAST) });
		}
	}
	if (b.hideBadge && !canHideBadge) errors.hideBadge = t('wl.badgeAgency');
	return errors;
}

/* ------------------------------------------------------------------ */
/* Demo store (no control plane)                                       */
/* ------------------------------------------------------------------ */

const DEMO_ORG = 'Demo Agency';
let demoInput: BrandingInput = {
	displayName: null,
	logoUrl: null,
	accentColor: null,
	footerText: null,
	hideBadge: false
};

/** The server's branding_out, computed locally (demo mode and previews). */
export function brandingView(input: BrandingInput, plan: string, orgName: string): Branding {
	const color = normalizeHex(input.accentColor ?? '') ?? DEFAULT_ACCENT;
	const onWhite = contrastRatio(color, '#ffffff');
	const onDark = contrastRatio(color, DARK_BG);
	const canHideBadge = planAllows(parsePlanId(plan), 'white_label');
	return {
		...input,
		orgName,
		plan,
		canHideBadge,
		effective: {
			displayName: input.displayName || orgName,
			accentColor: color,
			showBadge: !(input.hideBadge && canHideBadge)
		},
		contrast: {
			color,
			onWhite,
			onDark,
			minimum: MIN_CONTRAST,
			warnings: onDark < MIN_CONTRAST ? [t('wl.lowDark', { ratio: String(onDark) })] : []
		},
		limits: { ...LIMITS }
	};
}

/* ------------------------------------------------------------------ */
/* Fetchers                                                            */
/* ------------------------------------------------------------------ */

async function call(method: string, body?: unknown): Promise<Response> {
	return fetch(`${baseUrl()}/api/v1${withSite('/whitelabel')}`, {
		method,
		signal: AbortSignal.timeout(TIMEOUT_MS),
		credentials: 'include',
		headers: {
			'content-type': 'application/json',
			accept: 'application/json',
			...csrfHeaders(method)
		},
		body: body === undefined ? undefined : JSON.stringify(body)
	});
}

export const whitelabelApi = {
	get: async (): Promise<Branding> => {
		if (!hasControlPlane()) return { ...brandingView(demoInput, 'growth', DEMO_ORG), demo: true };
		const res = await call('GET');
		if (!res.ok) throw new Error(`control plane responded ${res.status}`);
		return (await res.json()) as Branding;
	},

	save: async (input: BrandingInput): Promise<Branding> => {
		if (!hasControlPlane()) {
			const errors = validateBranding(input, false);
			if (Object.keys(errors).length) throw new BrandingSaveError('Invalid branding', errors);
			demoInput = { ...input, accentColor: normalizeHex(input.accentColor ?? '') };
			return { ...brandingView(demoInput, 'growth', DEMO_ORG), demo: true };
		}
		const res = await call('PUT', input);
		if (res.ok) return (await res.json()) as Branding;
		let detail = t('common.answered', { status: String(res.status) });
		let errors: FieldErrors = {};
		try {
			const body = await res.json();
			if (typeof body.detail === 'string') detail = body.detail;
			const gate = planGateOf(body.detail);
			if (gate) detail = planGateText(gate);
			detail = serverErrorText(body) ?? detail;
			if (body.errors) errors = body.errors as FieldErrors;
		} catch {
			/* non-JSON error body */
		}
		if (res.status === 402) errors = { hideBadge: detail };
		throw new BrandingSaveError(detail, errors);
	}
};

/** URL of the printable client report, or null without a control plane. */
export function clientReportUrl(siteIds: string[], range: ReportRange): string | null {
	const base = baseUrl();
	if (!base || siteIds.length === 0) return null;
	const q = new URLSearchParams({ sites: siteIds.join(','), range });
	return `${base}/api/v1/whitelabel/report?${q.toString()}`;
}
