/**
 * Data calls for the product screens (`/api/v1/...`).
 *
 * With a control plane configured — every real setup — a call either returns
 * the server's answer or throws `ControlError` and reports the failure to
 * `controlHealth` (the app shell signs out on 401 and shows a retry banner
 * otherwise). It never substitutes invented data. Only without
 * `PUBLIC_CONTROL_URL` (unit tests, screenshot tooling) does `offline()`
 * answer; the (app) shell does not render product screens in that case.
 */
import { env } from '$env/dynamic/public';
import { csrfHeaders } from './csrf';
import { reportFailure } from './health.svelte';

// Generous on purpose: a failed call no longer falls back to example data, so
// a slow answer (a month-long ClickHouse aggregate, a busy control plane) is
// better than an error banner.
const TIMEOUT_MS = 10_000;

export class ControlError extends Error {
	constructor(
		readonly status: number,
		message: string
	) {
		super(message);
	}
}

export function liveBase(): string {
	return (env.PUBLIC_CONTROL_URL ?? '').replace(/\/$/, '');
}

async function request<T>(
	method: string,
	path: string,
	body: unknown,
	valid?: (v: unknown) => v is T
): Promise<T> {
	let res: Response;
	try {
		res = await fetch(`${liveBase()}/api/v1${path}`, {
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
		reportFailure(0);
		throw new ControlError(0, 'control plane unreachable');
	}
	if (!res.ok) {
		const code =
			res.status === 403
				? await res
						.clone()
						.json()
						.then((b: { code?: string }) => b?.code ?? null)
						.catch(() => null)
				: null;
		reportFailure(res.status, code);
		throw new ControlError(res.status, `control plane responded ${res.status}`);
	}
	let parsed: unknown;
	try {
		parsed = await res.json();
	} catch {
		reportFailure(res.status);
		throw new ControlError(res.status, 'control plane sent no JSON');
	}
	if (valid && !valid(parsed)) {
		reportFailure(res.status);
		throw new ControlError(res.status, 'unexpected payload');
	}
	return parsed as T;
}

/** GET `path` (under /api/v1, query and `?site=` included by the caller). */
export function liveGet<T>(
	path: string,
	offline: () => T,
	valid?: (v: unknown) => v is T
): Promise<T> {
	if (!liveBase()) return Promise.resolve(offline());
	return request<T>('GET', path, undefined, valid);
}

/** A write; same rules as `liveGet`. */
export function liveSend<T>(
	method: string,
	path: string,
	body: unknown,
	offline: () => T
): Promise<T> {
	if (!liveBase()) return Promise.resolve(offline());
	return request<T>(method, path, body);
}
