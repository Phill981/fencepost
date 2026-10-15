import { expect, test } from '@playwright/test';
import { Api } from '../support/api';
import { CONTROL, LAB_CONTROL, LAB_DASHBOARD } from '../support/env';

test('open lab mode: the overview renders without signing in', async ({ page }) => {
	await page.goto(`${LAB_DASHBOARD}/overview`);
	await expect(page).toHaveURL(`${LAB_DASHBOARD}/overview`);
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	// The lab resolves to the seeded demo site.
	await expect(page.getByLabel('Site', { exact: true })).toContainText('Demo Site');
	await expect(page.getByText('Requests').first()).toBeVisible();

	await page.goto(`${LAB_DASHBOARD}/login`);
	await expect(page.getByText('This deployment runs in open lab mode')).toBeVisible();
	const cfg = await (await page.request.get(`${LAB_CONTROL}/auth/config`)).json();
	expect(cfg).toMatchObject({ open_dashboard: true });
});

test('signed in without ClickHouse: stats are demo payloads and the overview says so', async ({
	page
}) => {
	const api = new Api(page.request);
	const { site } = await api.account('overview');
	const stats = await api.send<{ demo?: boolean; requests: number }>(
		'GET',
		`/api/v1/stats/overview?range=24h&site=${site.id}`
	);
	expect(stats.demo).toBe(true);
	expect((await page.request.get(`${CONTROL}/auth/config`)).ok()).toBe(true);

	await page.goto('/overview');
	await expect(page.getByRole('heading', { name: 'Overview', level: 1 })).toBeVisible();
	await expect(page.getByRole('status').filter({ hasText: 'Example data' })).toBeVisible();
	await expect(page.getByLabel('Site', { exact: true })).toContainText(site.name);
});
