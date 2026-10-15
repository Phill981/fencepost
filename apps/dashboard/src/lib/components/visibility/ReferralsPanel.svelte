<script lang="ts">
	/**
	 * Visits arriving FROM AI assistants (Referer host only, sample-weighted).
	 * Three states: `null` → the events store cannot answer yet (show the note,
	 * never numbers); `[]` → tracked, nothing in range; otherwise the table
	 * with each assistant's share of visits over the range as a sparkline.
	 */
	import {
		REFERRALS_EMPTY,
		REFERRALS_NOTE,
		referralRows,
		referralsState,
		shareLabel,
		type Referral
	} from '$lib/api/visibility';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import { fmtNum } from '$lib/utils/format';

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
	<h2 id="ref-title">Referrals from AI assistants</h2>
	{#if panelState === 'note'}
		<div class="empty panel-inset" data-state="note">
			<p class="title">Not tracked yet</p>
			<p class="body">{note ?? REFERRALS_NOTE}</p>
			<p class="body">
				Once it is, visits from chatgpt.com, perplexity.ai, claude.ai, gemini.google.com and
				copilot.microsoft.com appear here next to the crawler activity that earned them.
			</p>
		</div>
	{:else if panelState === 'empty'}
		<div class="empty panel-inset" data-state="empty">
			<p class="title">{REFERRALS_EMPTY}</p>
			<p class="body">
				Visits count here when the Referer host is an AI assistant such as chatgpt.com,
				perplexity.ai, claude.ai or gemini.google.com. Only the host is recorded, never the full
				URL.
			</p>
		</div>
	{:else}
		<div class="panel-inset table-wrap" data-state="table">
			<table class="data">
				<thead>
					<tr>
						<th>Assistant</th>
						<th>Referrer host</th>
						<th class="num">Visits</th>
						<th class="num">Share of visits</th>
						<th>Share over time</th>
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
						<td colspan="2">All AI assistants</td>
						<td class="num">{fmtNum(total)}</td>
						<td class="num">{shareLabel(rows.reduce((s, r) => s + r.sharePct, 0))}</td>
						<td></td>
					</tr>
				</tfoot>
			</table>
			<p class="hint">
				{#if demo}
					Demo data.
				{/if}
				Visits are scaled up from sampled events (1 in 10 allowed requests is reported). Only the Referer
				host is recorded.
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
