/**
 * What went wrong with the control plane on the current screen, for the app
 * shell: a 401 means the session ended (back to sign-in), anything else is a
 * banner with a retry. Data calls report here instead of inventing data.
 */
export const controlHealth = $state({
	/** Failed data calls since the last reset (unreachable, 5xx, unexpected body). */
	failures: 0,
	/** The control plane answered 401: the session is gone. */
	unauthorized: false
});

export function reportFailure(status: number): void {
	if (status === 401) controlHealth.unauthorized = true;
	else controlHealth.failures += 1;
}

export function resetHealth(): void {
	controlHealth.failures = 0;
	controlHealth.unauthorized = false;
}
