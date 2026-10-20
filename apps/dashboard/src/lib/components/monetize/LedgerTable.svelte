<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	/** Per-family ledger: what each verified crawler would be billed, and who declined. */
	import { fmtRevenue, type LedgerFamily } from '$lib/api/monetize';
	import { fmtNum } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let { rows }: { rows: LedgerFamily[] } = $props();
</script>

<div class="panel-inset table-wrap" use:scrollRegion>
	<table class="data">
		<thead>
			<tr>
				<th>{t('ppc.colFamily')}</th>
				<th>{t('ppc.colOperator')}</th>
				<th>{t('ppc.colIdentity')}</th>
				<th class="num">{t('ppc.colCharged')}</th>
				<th class="num">{t('ppc.colDeclined')}</th>
				<th class="num">{t('ppc.colWouldCharge')}</th>
				<th class="num">{t('ppc.colUnverified')}</th>
				<th class="num">{t('ppc.colBilled')}</th>
			</tr>
		</thead>
		<tbody>
			{#each rows as f (f.family)}
				<tr class:unverified={!f.verified}>
					<td>
						<span class="mono">{f.name}</span>
						<span class="fam-id mono">{f.family}</span>
					</td>
					<td>{f.operator}</td>
					<td>
						{#if f.verified}
							<span class="badge badge-allow">{t('bots.verified')}</span>
						{:else}
							<span class="badge badge-warn" title={t('ppc.cannotBill')}>{t('ppc.unverified')}</span
							>
						{/if}
					</td>
					<td class="num mono">{fmtNum(f.charged)}</td>
					<td class="num mono">{fmtNum(f.declined402)}</td>
					<td class="num mono">{fmtNum(f.wouldCharge)}</td>
					<td class="num mono">{fmtNum(f.unverified)}</td>
					<td class="num mono">
						{fmtRevenue(f.revenueUsd)}
						{#if f.wouldRevenueUsd > 0}
							<span class="sub would-have"
								>{t('ppc.monitorSuffix', { amount: fmtRevenue(f.wouldRevenueUsd) })}</span
							>
						{/if}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="hint">
		{t('ppc.ledgerHint1')}<span class="mono">crawler-max-price</span>{t('ppc.ledgerHint2')}
	</p>
</div>

<style>
	.table-wrap {
		overflow-x: auto;
	}
	.num {
		text-align: right;
	}
	.fam-id {
		display: block;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.sub {
		display: block;
		font-size: var(--text-xs);
	}
	tr.unverified td {
		color: var(--ink-2);
	}
	.hint {
		padding: 8px 12px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--border);
	}
</style>
