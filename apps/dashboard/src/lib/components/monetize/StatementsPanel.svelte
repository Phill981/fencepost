<script lang="ts">
	/**
	 * Monthly pay-per-crawl statements per crawler operator (stage 0: nothing is
	 * settled). Month picker, one row per operator with CSV/PDF exports, what
	 * was not billable, and the selected operator's statement with receipts.
	 */
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import {
		exportUrl,
		fmtMicros,
		monthLabel,
		statementsApi,
		type StatementsView
	} from '$lib/api/statements';
	import { i18n, intlTag, t } from '$lib/i18n';
	import { fmtInt } from '$lib/utils/format';
	import StatementDetail from './StatementDetail.svelte';

	let month = $state<string | undefined>(undefined);
	let view = $state<StatementsView | null>(null);
	let failed = $state(false);
	let selected = $state<string | null>(null);

	$effect(() => {
		const m = month;
		failed = false;
		statementsApi
			.list(m)
			.then((v) => (view = v))
			.catch(() => {
				view = null;
				failed = true;
			});
	});

	function pick(e: Event) {
		month = (e.currentTarget as HTMLSelectElement).value;
		selected = null;
	}

	const label = (m: string) => monthLabel(m, intlTag());
	const nb = $derived(view?.notBillable);
	const unverifiedTotal = $derived(nb ? nb.unverified.reduce((s, u) => s + u.requests, 0) : 0);
</script>

<section class="panel section" aria-labelledby="stmt-title" data-testid="statements">
	<div class="head">
		<h2 id="stmt-title">
			{t('stmt.title')}
			{#if view?.demo}<span class="demo mono" data-testid="statements-demo"
					>{t('ppc.demoData')}</span
				>{/if}
		</h2>
		{#if view}
			<label class="month">
				<span>{t('stmt.month')}</span>
				<select class="input" value={view.month} onchange={pick} data-testid="statement-month">
					{#each view.months as m (m)}
						<option value={m}
							>{label(m)}{m === view.months[0] ? ` (${t('stmt.inProgress')})` : ''}</option
						>
					{/each}
				</select>
			</label>
		{/if}
	</div>
	<p class="lede">{t('stmt.lede')}</p>

	{#if failed}
		<p class="error" role="alert">{t('stmt.error')}</p>
	{:else if !view}
		<p class="muted mono" role="status">{t('stmt.loading')}</p>
	{:else if view.operators.length === 0}
		<p class="muted">{t('stmt.none')}</p>
	{:else}
		<div class="panel-inset table-wrap" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('stmt.colOperator')}</th>
						<th class="num">{t('stmt.colBillable')}</th>
						<th class="num">{t('stmt.colGross')}</th>
						<th class="num">{t('stmt.colCommission', { pct: view.commissionPct })}</th>
						<th class="num">{t('stmt.colNet')}</th>
						<th class="num">{t('stmt.colUnsigned')}</th>
						<th>{t('stmt.colActions')}</th>
					</tr>
				</thead>
				<tbody>
					{#each view.operators as op (op.operator)}
						{@const csv = exportUrl(view.month, op.operator, 'csv', i18n.locale)}
						{@const pdf = exportUrl(view.month, op.operator, 'pdf', i18n.locale)}
						<tr class:selected={selected === op.operator} data-testid="statement-row">
							<td>{op.name}</td>
							<td class="num mono">{fmtInt(op.requests)}</td>
							<td class="num mono">{fmtMicros(op.gross.micros)}</td>
							<td class="num mono informational">{fmtMicros(op.commission.micros)}</td>
							<td class="num mono">{fmtMicros(op.net.micros)}</td>
							<td class="num mono muted">{fmtInt(op.unsigned.requests)}</td>
							<td class="actions">
								<button
									type="button"
									class="btn btn-sm"
									aria-label={t('stmt.viewFor', { operator: op.name })}
									aria-pressed={selected === op.operator}
									onclick={() => (selected = selected === op.operator ? null : op.operator)}
									>{t('stmt.view')}</button
								>
								{#if op.requests > 0 && csv && pdf}
									<a
										class="btn btn-sm"
										href={csv}
										download
										aria-label={t('stmt.csvFor', { operator: op.name })}>{t('stmt.csv')}</a
									>
									<a
										class="btn btn-sm"
										href={pdf}
										download
										aria-label={t('stmt.pdfFor', { operator: op.name })}>{t('stmt.pdf')}</a
									>
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
				<tfoot>
					<tr>
						<th scope="row">{t('stmt.total')}</th>
						<td class="num mono">{fmtInt(view.totals.requests)}</td>
						<td class="num mono">{fmtMicros(view.totals.gross.micros)}</td>
						<td class="num mono informational">{fmtMicros(view.totals.commission.micros)}</td>
						<td class="num mono">{fmtMicros(view.totals.net.micros)}</td>
						<td class="num mono muted">{fmtInt(view.notBillable.unsigned.requests)}</td>
						<td></td>
					</tr>
				</tfoot>
			</table>
		</div>
		<p class="note" data-testid="statement-commission-note">
			{t('stmt.commissionNote', { pct: view.commissionPct })}
		</p>

		{#if nb}
			<h3>{t('stmt.notBillableTitle')}</h3>
			<dl class="facts" data-testid="not-billable">
				<dt>{t('stmt.unsigned')}</dt>
				<dd class="mono">{fmtInt(nb.unsigned.requests)} · {fmtMicros(nb.unsigned.micros)}</dd>
				<dt>{t('stmt.unverified')}</dt>
				<dd class="mono">{fmtInt(unverifiedTotal)}</dd>
				<dt>{t('stmt.declined')}</dt>
				<dd class="mono">{fmtInt(nb.declined402)}</dd>
				<dt>{t('stmt.monitor')}</dt>
				<dd class="mono">{fmtInt(nb.wouldCharge)}</dd>
			</dl>
		{/if}

		{#if selected}
			{#key `${view.month}/${selected}`}
				<StatementDetail
					month={view.month}
					operator={selected}
					monthText={label(view.month)}
					onclose={() => (selected = null)}
				/>
			{/key}
		{/if}
	{/if}
</section>

<style>
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		margin-bottom: 8px;
	}
	.demo {
		margin-left: 8px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
	}
	.month {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.lede,
	.note {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0 0 12px;
	}
	.note {
		margin-top: 8px;
		font-size: var(--text-xs);
	}
	.table-wrap {
		overflow-x: auto;
	}
	.num {
		text-align: right;
	}
	.informational {
		color: var(--ink-2);
		font-style: italic;
	}
	.actions {
		display: flex;
		gap: 6px;
		white-space: nowrap;
	}
	.actions a {
		text-decoration: none;
	}
	tr.selected td {
		background: var(--ink-soft);
	}
	tfoot th,
	tfoot td {
		font-weight: 600;
		border-top: 1px solid var(--border);
	}
	h3 {
		margin: 16px 0 8px;
		font-size: var(--text-sm);
	}
	.facts {
		display: grid;
		grid-template-columns: 1fr auto;
		gap: 4px 16px;
		margin: 0;
		font-size: var(--text-sm);
	}
	.facts dt {
		color: var(--ink-2);
	}
	.facts dd {
		margin: 0;
		text-align: right;
	}
	.error {
		color: var(--warn);
		font-size: var(--text-sm);
	}
</style>
