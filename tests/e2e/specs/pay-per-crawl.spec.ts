import { readFile } from 'node:fs/promises';
import { expect, test, type Page } from '@playwright/test';
import { Api } from '../support/api';

// Pay-per-crawl stage 0: the monthly statement per crawler operator on
// /monetize, its receipts and the CSV + PDF exports. The e2e control plane has
// no ClickHouse, so it serves the flagged demo statement (41,200 signed OpenAI
// requests at $0.002) — the same code path, the same exports.

async function download(page: Page, name: string) {
	const [file] = await Promise.all([
		page.waitForEvent('download'),
		page.getByRole('link', { name }).click()
	]);
	return { name: file.suggestedFilename(), body: await readFile(await file.path()) };
}

test('monthly statement per operator: table, detail with receipts, CSV and PDF', async ({
	page
}) => {
	const api = new Api(page.request);
	const { site } = await api.account('ppc-statements');

	await page.goto('/monetize');
	const panel = page.getByTestId('statements');
	await expect(panel.getByRole('heading', { name: /^Monthly statements/ })).toBeVisible();
	await expect(panel.getByTestId('statements-demo')).toBeVisible(); // no ClickHouse in e2e

	const openai = panel.getByTestId('statement-row').filter({ hasText: 'OpenAI' });
	await expect(openai).toContainText('41,200');
	await expect(openai).toContainText('$82.40');
	await expect(openai).toContainText('$12.36'); // 15 % commission, informational
	await expect(panel.getByTestId('statement-commission-note')).toContainText(
		'would apply once settlement is live'
	);
	await expect(panel.getByTestId('not-billable')).toContainText('not signed with Web Bot Auth');

	await panel.getByRole('button', { name: 'View the statement for OpenAI' }).click();
	const detail = panel.getByTestId('statement-detail');
	await expect(detail.getByTestId('statement-summary')).toHaveText(
		/^OpenAI requested 41,200 pages from you in \w+ \d{4} at \$0\.002 = \$82\.40\.$/
	);
	await expect(detail.getByTestId('statement-commission')).toHaveText('−$12.36');
	const receipts = detail.getByTestId('receipts').locator('tbody tr');
	await expect(receipts).toHaveCount(100);
	await expect(receipts.first()).toContainText(/fpr_[a-z2-7]{24}/);
	await detail.getByRole('button', { name: 'Show more receipts' }).click();
	await expect(receipts).toHaveCount(200);
	await expect(detail).toContainText('200 of 41,200 receipts');

	const csv = await download(page, 'Download all receipts for OpenAI as CSV');
	expect(csv.name).toMatch(
		new RegExp(`^fencepost-pay-per-crawl-${site.id}-\\d{4}-\\d{2}-openai-demo\\.csv$`)
	);
	const lines = csv.body.toString('utf8').trimEnd().split('\r\n');
	expect(lines[0]).toBe(
		'receipt_id,timestamp_utc,operator,family,crawler,path,price,currency,site_id,verified,signed'
	);
	expect(lines).toHaveLength(41_200 + 1);
	const firstShown = (await receipts.first().locator('td').nth(1).textContent())?.trim();
	expect(lines[1].startsWith(`${firstShown},`)).toBe(true); // the page and the CSV share ids
	expect(lines[1]).toContain(',openai,openai:chatgpt-user,');
	expect(lines[1]).toContain(`,0.002,USD,${site.id},1,1`);

	const pdf = await download(page, 'Download the statement for OpenAI as PDF');
	expect(pdf.name).toMatch(/-openai-demo\.pdf$/);
	expect(pdf.body.subarray(0, 5).toString('latin1')).toBe('%PDF-');
	expect(pdf.body.length).toBeGreaterThan(10_000);
});

test('statements follow the month picker; months outside the window are refused', async ({
	page
}) => {
	const api = new Api(page.request);
	const { site } = await api.account('ppc-months');

	await page.goto('/monetize');
	const month = page.getByTestId('statement-month');
	await expect(month).toBeVisible();
	const options = await month
		.locator('option')
		.evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
	expect(options).toHaveLength(12);
	const [statementsReq] = await Promise.all([
		page.waitForRequest((r) => r.url().includes(`/monetize/statements?month=${options[1]}`)),
		month.selectOption(options[1])
	]);
	expect(statementsReq.url()).toContain(`site=${site.id}`);
	await expect(page.getByTestId('statement-row').filter({ hasText: 'OpenAI' })).toContainText(
		'$82.40'
	);

	// A month outside the window is refused, not invented.
	const old = await page.request.get(
		`${api.base}/api/v1/monetize/statements?month=2001-01&site=${site.id}`
	);
	expect(old.status()).toBe(422);
});
