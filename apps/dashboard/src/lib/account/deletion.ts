import type { DeletionPlan } from '$lib/api/account';

/**
 * Where "Delete my account" stands: blocked while the user is the last owner
 * of an org with other members; otherwise ready once the user typed their
 * address, acknowledged the orgs that go with the account and, with 2FA on,
 * entered a code.
 */
export type DeletionState = 'loading' | 'blocked' | 'ready' | 'incomplete';

export function deletionState(
	plan: DeletionPlan | null,
	input: { typed: string; email: string; ackOrgs: boolean; code: string }
): DeletionState {
	if (!plan) return 'loading';
	if (plan.blocking.length > 0) return 'blocked';
	if (plan.deleted_with_account.length > 0 && !input.ackOrgs) return 'incomplete';
	if (!typedEmailMatches(input.typed, input.email)) return 'incomplete';
	if (plan.mfa_required && input.code.replace(/\s/g, '').length < 6) return 'incomplete';
	return 'ready';
}

export function typedEmailMatches(typed: string, email: string): boolean {
	return typed.trim().toLowerCase() === email.trim().toLowerCase() && email.trim() !== '';
}
