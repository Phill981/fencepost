import { expect, test } from '@playwright/test';
import { Api } from '../support/api';
import { CONTROL } from '../support/env';

// No demo or open mode: every product screen needs a session.
for (const path of ['/overview', '/traffic?range=7d', '/bots', '/settings', '/billing']) {
	test(`without a session ${path} goes to sign-in, never to mock data`, async ({ page }) => {
		const calls: string[] = [];
		page.on('request', (r) => {
			if (r.url().includes('/api/v1/')) calls.push(r.url());
		});
		await page.goto(path);
		await expect(page).toHaveURL(
			(url) =>
				url.pathname === '/login' &&
				url.searchParams.get('next') === (path === '/overview' ? null : path)
		);
		await expect(page.getByRole('heading', { name: 'Sign in', level: 1 })).toBeVisible();
		await expect(page.getByRole('navigation', { name: 'Primary' })).toHaveCount(0);
		expect(calls, 'no data call before the session check').toEqual([]);
	});
}

test('the control plane has no open mode any more', async ({ page }) => {
	const cfg = await (await page.request.get(`${CONTROL}/auth/config`)).json();
	expect(cfg).not.toHaveProperty('open_dashboard');
	expect(cfg).toMatchObject({ dev_links: true, environment: 'test' });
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
