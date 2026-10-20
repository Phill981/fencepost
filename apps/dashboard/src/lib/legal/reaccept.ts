/**
 * Material changes to the terms or the privacy policy the signed-in user has
 * not accepted yet (apps/control admin/api.py: `GET /auth/legal/pending`,
 * `POST /auth/legal/accept`). Any failure to ask counts as "nothing pending":
 * an unreachable control plane must not lock anyone out of the app.
 */
import { controlBase } from '$lib/api/request';
import { csrfHeaders } from '$lib/api/csrf';

export interface PendingDoc {
	document: 'terms' | 'privacy';
	version: string;
	effective_at: string | null;
	summary: Partial<Record<'de' | 'en', string | null>>;
	title: Partial<Record<'de' | 'en', string | null>>;
}

export async function pendingConsents(): Promise<PendingDoc[]> {
	if (!controlBase()) return [];
	try {
		const res = await fetch(`${controlBase()}/auth/legal/pending`, {
			credentials: 'include',
			signal: AbortSignal.timeout(5000),
			headers: { accept: 'application/json' }
		});
		if (!res.ok) return [];
		const body = (await res.json()) as { pending?: PendingDoc[] };
		return Array.isArray(body.pending) ? body.pending : [];
	} catch {
		return [];
	}
}

export async function acceptConsent(document: string, version: string): Promise<void> {
	const res = await fetch(`${controlBase()}/auth/legal/accept`, {
		method: 'POST',
		credentials: 'include',
		signal: AbortSignal.timeout(8000),
		headers: { 'content-type': 'application/json', accept: 'application/json', ...csrfHeaders() },
		body: JSON.stringify({ document, version })
	});
	if (!res.ok) throw new Error(String(res.status));
}
