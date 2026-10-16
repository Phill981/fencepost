<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	/**
	 * Visits arriving FROM AI assistants (Referer host only, sample-weighted).
	 * Three states: `null` → the events store cannot answer yet (show the note,
	 * never numbers); `[]` → tracked, nothing in range; otherwise the table
	 * with each assistant's share of visits over the range as a sparkline.
	 */
	import {
		REFERRALS_NOTE,
		referralRows,
		referralsState,
		shareLabel,
		type Referral
	} from '$lib/api/visibility';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import { fmtNum } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	let {
		referrals,
		note,
		demo = false
	}: { referrals: Referral[] | null; note?: string; demo?: boolean } = $props();

	const panelState = $derived(referralsState(referrals));
	const rows = $derived(referrals ? referralRows(referrals) : []);
	const total = $derived(rows.reduce((s, r) => s + r.visits, 0));
</script>

<section class="panel section" aria-labelledby="ref-title">
	<h2 id="ref-title">{t('vis.refTitle')}</h2>
	{#if panelState === 'note'}
		<div class="empty panel-inset" data-state="note">
			<p class="title">{t('vis.refNotTracked')}</p>
			<p class="body">{note ?? REFERRALS_NOTE}</p>
			<p class="body">
				{t('vis.refOnce')}
			</p>
		</div>
	{:else if panelState === 'empty'}
		<div class="empty panel-inset" data-state="empty">
			<p class="title">{t('vis.refEmpty')}</p>
			<p class="body">
				{t('vis.refEmptyBody')}
			</p>
		</div>
	{:else}
		<div class="panel-inset table-wrap" data-state="table" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('vis.assistant')}</th>
						<th>{t('vis.refHost')}</th>
						<th class="num">{t('vis.visits')}</th>
						<th class="num">{t('vis.shareVisits')}</th>
						<th>{t('vis.shareTime')}</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as r (r.host)}
						<tr>
							<td>{r.assistant}</td>
							<td class="mono">{r.host}</td>
							<td class="num">{fmtNum(r.visits)}</td>
							<td class="num">{shareLabel(r.sharePct)}</td>
							<td>
								<Sparkline data={r.spark} width={80} height={18} stroke="var(--accent)" />
							</td>
						</tr>
					{/each}
				</tbody>
				<tfoot>
					<tr>
						<td colspan="2">{t('vis.allAssistants')}</td>
						<td class="num">{fmtNum(total)}</td>
						<td class="num">{shareLabel(rows.reduce((s, r) => s + r.sharePct, 0))}</td>
						<td></td>
					</tr>
				</tfoot>
			</table>
			<p class="hint">
				{#if demo}
					{t('vis.demo')}
				{/if}
				{t('vis.refHint')}
			</p>
		</div>
	{/if}
</section>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
	.table-wrap {
		overflow-x: auto;
	}
	tfoot td {
		font-weight: 600;
		border-top: 1px solid var(--rule);
	}
	.empty {
		padding: 20px 24px;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.title {
		font-weight: 600;
	}
	.body {
		color: var(--ink-2);
		font-size: var(--text-sm);
		max-width: 64ch;
	}
	.hint {
		padding: 8px 12px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--rule);
	}
</style>
