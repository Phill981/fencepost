/** Who is using the shell: set by the (app) layout's guard, read by the user menu. */
import type { Me } from '../api/auth';

export const session = $state({
	/** null until the guard has decided. */
	mode: null as 'mock' | 'open' | 'session' | null,
	me: null as Me | null
});
