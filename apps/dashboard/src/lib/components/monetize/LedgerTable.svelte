<script lang="ts">
	/** Per-family ledger: what each verified crawler would be billed, and who declined. */
	import { fmtRevenue, type LedgerFamily } from '$lib/api/monetize';
	import { fmtNum } from '$lib/utils/format';

	let { rows }: { rows: LedgerFamily[] } = $props();
</script>

<div class="panel-inset table-wrap">
	<table class="data">
		<thead>
			<tr>
				<th>Family</th>
				<th>Operator</th>
				<th>Identity</th>
				<th class="num">Charged</th>
				<th class="num">Declined (402)</th>
				<th class="num">Would charge</th>
				<th class="num">Unverified</th>
				<th class="num">Would be billed</th>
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
							<span class="badge badge-allow">verified</span>
						{:else}
							<span class="badge badge-warn" title="Cannot be billed: identity not verified"
								>unverified</span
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
							<span class="sub would-have">+{fmtRevenue(f.wouldRevenueUsd)} monitor</span>
						{/if}
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="hint">
		Charged = verified crawler agreed to the price (<span class="mono">crawler-max-price</span>) and
		got the page. Declined = got HTTP 402. Would charge = the rule is in monitor mode, nothing was
		changed. Amounts are what would be billed; nothing is settled.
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
		border-top: 1px solid var(--rule);
	}
</style>
