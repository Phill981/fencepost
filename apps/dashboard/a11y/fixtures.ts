import type { Page } from '@playwright/test';

/** Placeholder origin for the control plane; nothing listens there. */
export const CONTROL_ORIGIN = 'http://127.0.0.1:15299';

export async function mockControlPlane(page: Page) {
	void page;
}
