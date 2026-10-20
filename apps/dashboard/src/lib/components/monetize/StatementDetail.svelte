<script lang="ts">
	/** One operator's statement for one month: line items, commission, receipts. */
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import {
		fmtMicros,
		RECEIPTS_PAGE,
		statementsApi,
		summarySentence,
		type Receipt,
		type StatementDetail
	} from '$lib/api/statements';
	import { t } from '$lib/i18n';
	import { fmtNum } from '$lib/utils/format';

	let {
		month,
		operator,
		monthText,
		onclose
	}: { month: string; operator: string; monthText: string; onclose: () => void } = $props();

	let detail = $state<StatementDetail | null>(null);
	let receipts = $state<Receipt[]>([]);
	let failed = $state(false);
	let loading = $state(false);

	async function load(offset: number) {
		loading = true;
		try {
			const d = await statementsApi.detail(month, operator, offset, RECEIPTS_PAGE);
			detail = d;
			receipts = offset === 0 ? d.receipts : [...receipts, ...d.receipts];
		} catch {
			failed = true;
		} finally {
			loading = false;
		}
	}

	$effect(() => {
		load(0);
	});

	const fmtTs = (iso: string) => iso.replace('T', ' ').replace(/\.\d+Z$|Z$/, '');
</script>

<article
	class="detail panel-inset"
	aria-labelledby="stmt-detail-title"
	data-testid="statement-detail"
>
	<div class="head">
		<h3 id="stmt-detail-title">
			{t('stmt.detailTitle', { operator: detail?.statement.name ?? operator, month: monthText })}
		</h3>
		<button type="button" class="btn btn-sm btn-ghost" onclick={onclose}>{t('stmt.close')}</button>
	</div>

	{#if failed}
		<p class="error" role="alert">{t('stmt.error')}</p>
	{:else if !detail}
		<p class="muted mono" role="status">{t('stmt.loading')}</p>
	{:else}
		{@const op = detail.statement}
		<p class="summary" data-testid="statement-summary">{summarySentence(op, monthText)}</p>

		<table class="data lines">
			<thead>
				<tr>
					<th>{t('stmt.colCrawler')}</th>
					<th class="num">{t('stmt.colPrice')}</th>
					<th class="num">{t('stmt.colRequests')}</th>
					<th class="num">{t('stmt.colAmount')}</th>
				</tr>
			</thead>
			<tbody>
				{#each op.lines as li (`${li.family}:${li.priceMicros}`)}
					<tr>
						<td><span class="mono">{li.name}</span> <span class="fam mono">{li.family}</span></td>
						<td class="num mono">{fmtMicros(li.priceMicros)}</td>
						<td class="num mono">{fmtNum(li.requests)}</td>
						<td class="num mono">{fmtMicros(li.amount.micros)}</td>
					</tr>
				{/each}
			</tbody>
			<tfoot>
				<tr>
					<th scope="row" colspan="3">{t('stmt.gross')}</th>
					<td class="num mono">{fmtMicros(op.gross.micros)}</td>
				</tr>
				<tr class="informational">
					<th scope="row" colspan="3">{t('stmt.commission', { pct: detail.commissionPct })}</th>
					<td class="num mono" data-testid="statement-commission"
						>−{fmtMicros(op.commission.micros)}</td
					>
				</tr>
				<tr>
					<th scope="row" colspan="3">{t('stmt.net')}</th>
					<td class="num mono">{fmtMicros(op.net.micros)}</td>
				</tr>
			</tfoot>
		</table>

		<dl class="facts">
			<dt>{t('stmt.unsigned')}</dt>
			<dd class="mono">{fmtNum(op.unsigned.requests)} · {fmtMicros(op.unsigned.micros)}</dd>
			<dt>{t('stmt.unverified')}</dt>
			<dd class="mono">{fmtNum(op.unverified)}</dd>
			<dt>{t('stmt.declined')}</dt>
			<dd class="mono">{fmtNum(op.declined402)}</dd>
			<dt>{t('stmt.monitor')}</dt>
			<dd class="mono">{fmtNum(op.wouldCharge)}</dd>
		</dl>

		<h4>{t('stmt.receipts')}</h4>
		{#if detail.receiptCount === 0}
			<p class="muted">{t('stmt.noReceipts')}</p>
		{:else}
			<p class="muted small" role="status">
				{t('stmt.receiptsCount', {
					shown: fmtNum(receipts.length),
					n: fmtNum(detail.receiptCount)
				})}
			</p>
			<div class="table-wrap" use:scrollRegion>
				<table class="data receipts" data-testid="receipts">
					<thead>
						<tr>
							<th>{t('stmt.colTime')}</th>
							<th>{t('stmt.colReceipt')}</th>
							<th>{t('stmt.colCrawler')}</th>
							<th>{t('stmt.colPath')}</th>
							<th class="num">{t('stmt.colPrice')}</th>
						</tr>
					</thead>
					<tbody>
						{#each receipts as r (r.receipt)}
							<tr>
								<td class="mono">{fmtTs(r.ts)}</td>
								<td class="mono">{r.receipt}</td>
								<td class="mono">{r.name}</td>
								<td class="mono path" title={r.path}>{r.path}</td>
								<td class="num mono">{fmtMicros(r.priceMicros)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if receipts.length < detail.receiptCount}
				<button
					type="button"
					class="btn btn-sm more"
					disabled={loading}
					onclick={() => load(receipts.length)}>{t('stmt.more')}</button
				>
			{/if}
			<p class="muted small">{t('stmt.exportHint')}</p>
		{/if}
	{/if}
</article>

<style>
	.detail {
		margin-top: 16px;
		padding: 12px 16px;
	}
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
	}
	h3 {
		margin: 0;
		font-size: var(--text-sm);
	}
	h4 {
		margin: 16px 0 4px;
		font-size: var(--text-sm);
	}
	.summary {
		margin: 12px 0;
		font-size: var(--text-md, var(--text-sm));
		font-weight: 600;
	}
	.num {
		text-align: right;
	}
	.fam {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.informational {
		color: var(--ink-2);
		font-style: italic;
	}
	tfoot th {
		text-align: left;
		font-weight: 600;
	}
	.facts {
		display: grid;
		grid-template-columns: 1fr auto;
		gap: 4px 16px;
		margin: 12px 0 0;
		font-size: var(--text-sm);
	}
	.facts dt {
		color: var(--ink-2);
	}
	.facts dd {
		margin: 0;
		text-align: right;
	}
	.table-wrap {
		overflow-x: auto;
		max-height: 420px;
		overflow-y: auto;
	}
	.path {
		max-width: 280px;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.small {
		font-size: var(--text-xs);
		margin: 6px 0;
	}
	.more {
		margin-top: 8px;
	}
	.error {
		color: var(--warn);
		font-size: var(--text-sm);
	}
</style>
