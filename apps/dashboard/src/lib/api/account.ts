/**
 * Settings → Account (apps/control api/account.py, api/admin.py): notification
 * preferences, email change, sessions, export, deletion. Like `./auth.ts`
 * there is no mock fallback; a failed call throws an `ApiError`.
 */
import { ApiError, call, type Me } from './auth';

export type NotificationKind =
	| 'new_family'
	| 'spike'
	| 'block_rate'
	| 'low_confidence'
	| 'anomaly'
	| 'content_theft'
	| 'weekly_digest'
	| 'trial_ending';

export interface NotificationPrefs {
	/** false: unsubscribed from every notification (the one-click meaning). */
	all_enabled: boolean;
	kinds: Record<NotificationKind, boolean>;
	groups: Record<string, NotificationKind[]>;
	/** Mail that is always sent (sign-in, security, invites, payment). */
	mandatory: string[];
}

export interface SessionRow {
	id: string;
	created_at: string;
	last_seen_at: string;
	expires_at: string;
	/** Browser and OS only; the control plane never stores the raw User-Agent. */
	user_agent: string | null;
	device?: { browser: string | null; os: string | null };
	/** The /24 or /48 the session was created from; null for older sessions. */
	ip_prefix: string | null;
	current: boolean;
}

export interface PlanOrg {
	id: string;
	name: string;
	role: 'owner' | 'admin' | 'member';
	members: number;
	sites: number;
}

export interface DeletionPlan {
	/** Only owner of an org with other members: ownership must move first. */
	blocking: PlanOrg[];
	/** Only member: the org is deleted with the account. */
	deleted_with_account: PlanOrg[];
	/** Someone else owns it too: only the membership ends. */
	kept: PlanOrg[];
	mfa_required: boolean;
}

export interface OrgMember {
	user_id: string;
	email: string;
	role: 'owner' | 'admin' | 'member';
}

export interface DeletePreview {
	confirm_required: true;
	confirm_token: string;
	expires_in: number;
}

export const accountApi = {
	notifications: () => call<NotificationPrefs>('GET', '/auth/notifications'),
	saveNotifications: (patch: {
		all?: boolean;
		kinds?: Partial<Record<NotificationKind, boolean>>;
	}) => call<NotificationPrefs>('PUT', '/auth/notifications', patch),

	/** `code`: an authenticator code, required when two-factor is on (re-authentication). */
	requestEmailChange: (email: string, code?: string) =>
		call<{ sent: true; email: string; expires_in: number }>('POST', '/auth/email-change', {
			email,
			...(code ? { code } : {})
		}),
	cancelEmailChange: () => call<void>('DELETE', '/auth/email-change'),
	confirmEmailChange: (token: string) =>
		call<{ ok: true; email: string }>('POST', '/auth/email-change/confirm', { token }),

	sessions: () => call<SessionRow[]>('GET', '/auth/sessions'),
	revokeSession: (id: string) => call<void>('DELETE', `/auth/sessions/${encodeURIComponent(id)}`),
	revokeOthers: () => call<{ revoked: number }>('POST', '/auth/sessions/revoke-others'),

	exportData: () => call<Record<string, unknown>>('GET', '/auth/export'),

	deletionPlan: () => call<DeletionPlan>('GET', '/auth/account/deletion'),
	members: (orgId: string) =>
		call<OrgMember[]>('GET', `/api/v1/orgs/${encodeURIComponent(orgId)}/members`),
	makeOwner: (orgId: string, userId: string) =>
		call<OrgMember>(
			'PATCH',
			`/api/v1/orgs/${encodeURIComponent(orgId)}/members/${encodeURIComponent(userId)}`,
			{ role: 'owner' }
		),
	/** Step 1 (no `confirm`) returns a token; step 2 deletes. */
	deleteAccount: (body: {
		delete_owned_orgs: boolean;
		confirm?: string;
		confirm_email?: string;
		code?: string;
	}) =>
		call<DeletePreview | { user_id: string; deleted_orgs: string[] }>(
			'POST',
			'/api/v1/account/delete',
			body
		),

	/**
	 * "Language (emails and app)": stored on the account where the control
	 * plane supports it. Older control planes answer 404/405/422; the choice
	 * then lives in this browser only, which is what the caller already did.
	 */
	saveLocale: async (locale: 'en' | 'de'): Promise<Me | null> => {
		try {
			return await call<Me>('PATCH', '/auth/me', { locale });
		} catch (e) {
			if (e instanceof ApiError && [404, 405, 422].includes(e.status)) return null;
			throw e;
		}
	}
};

/** Offer `data` as a JSON file download (the export). */
export function downloadJson(data: unknown, filename: string): void {
	const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
	const url = URL.createObjectURL(blob);
	const a = document.createElement('a');
	a.href = url;
	a.download = filename;
	document.body.appendChild(a);
	a.click();
	a.remove();
	setTimeout(() => URL.revokeObjectURL(url), 1000);
}
