/**
 * What went wrong with the control plane on the current screen, for the app
 * shell: a 401 means the session ended (back to sign-in), anything else is a
 * banner with a retry. Data calls report here instead of inventing data.
 */
export const controlHealth = $state({
	/** Failed data calls since the last reset (unreachable, 5xx, unexpected body). */
	failures: 0,
	/** The control plane answered 401: the session is gone. */
	unauthorized: false,
	/** 403 `org_mfa_required`: the org's two-factor deadline passed (enrolment only). */
	mfaRequired: false
});

/** The refusal code that limits a member without two-factor to enrolment. */
export const ORG_MFA_REQUIRED = 'org_mfa_required';

export function reportFailure(status: number, code?: string | null): void {
	if (status === 401) controlHealth.unauthorized = true;
	else if (status === 403 && code === ORG_MFA_REQUIRED) controlHealth.mfaRequired = true;
	else controlHealth.failures += 1;
}

export function resetHealth(): void {
	controlHealth.failures = 0;
	controlHealth.unauthorized = false;
	controlHealth.mfaRequired = false;
}
