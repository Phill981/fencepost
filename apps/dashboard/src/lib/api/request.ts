/**
 * Strict control-plane calls for screens that write (Settings, Alerts).
 *
 * Unlike `./index.ts`, nothing here falls back to mock data: a refused or
 * failed request throws `ApiError` with the server's `detail`, so the screen
 * can show the reason. Modules check `hasControlPlane()` first and serve
 * their demo store only when no control plane is configured at all.
 */
import { env } from '$env/dynamic/public';
import { planGateText, serverErrorText } from '$lib/i18n/server';
import { t } from '$lib/i18n/translate';
import { planGateOf, type PlanGate } from '$lib/plans';
import { csrfHeaders } from './csrf';
import { controlHealth, ORG_MFA_REQUIRED } from './health.svelte';
import { withSite } from './site';

const TIMEOUT_MS = 6000;

export class ApiError extends Error {
	constructor(
		message: string,
		readonly status: number,
		/** Set when the control plane refused the call for the org's plan (402). */
		readonly gate: PlanGate | null = null
	) {
		super(message);
	}
}

export function controlBase(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

export function hasControlPlane(): boolean {
	return controlBase() !== '';
}

export function detailOf(body: unknown): string | null {
	if (!body || typeof body !== 'object') return null;
	const translated = serverErrorText(body);
	if (translated) return translated;
	const detail = (body as { detail?: unknown }).detail;
	if (typeof detail === 'string') return detail;
	const gate = planGateOf(detail);
	if (gate) return planGateText(gate);
	if (Array.isArray(detail) && detail.length > 0) {
		// FastAPI validation errors: [{loc, msg, ...}]
		const first = detail[0] as { msg?: unknown };
		if (typeof first?.msg === 'string') return first.msg;
	}
	return null;
}

/**
 * `path` is under /api/v1; `site: false` leaves the selected site off (calls
 * that are not site-scoped, e.g. accepting an invite).
 */
export async function call<T>(
	method: string,
	path: string,
	body?: unknown,
	opts: { site?: boolean } = {}
): Promise<T> {
	const url = `${controlBase()}/api/v1${opts.site === false ? path : withSite(path)}`;
	let res: Response;
	try {
		res = await fetch(url, {
			method,
			signal: AbortSignal.timeout(TIMEOUT_MS),
			credentials: 'include',
			headers: {
				accept: 'application/json',
				...(body === undefined ? {} : { 'content-type': 'application/json' }),
				...csrfHeaders(method)
			},
			body: body === undefined ? undefined : JSON.stringify(body)
		});
	} catch {
		throw new ApiError(t('common.unreachable'), 0);
	}
	if (!res.ok) {
		let detail: string | null = null;
		let gate: PlanGate | null = null;
		try {
			const body = await res.json();
			detail = detailOf(body);
			if (res.status === 403 && (body as { code?: unknown })?.code === ORG_MFA_REQUIRED)
				controlHealth.mfaRequired = true;
			gate = planGateOf((body as { detail?: unknown })?.detail);
		} catch {
			/* not JSON */
		}
		throw new ApiError(
			detail ?? t('common.answered', { status: String(res.status) }),
			res.status,
			gate
		);
	}
	if (res.status === 204) return undefined as T;
	return (await res.json()) as T;
}

export function errorText(e: unknown, fallback: string): string {
	return e instanceof Error && e.message ? e.message : fallback;
}
