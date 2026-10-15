<script lang="ts">
	/**
	 * Visits arriving FROM AI assistants. `referrals === null` means the data is
	 * not collected yet — show the note, never numbers.
	 */
	import { REFERRALS_NOTE, type Referral } from '$lib/api/visibility';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import { fmtNum } from '$lib/utils/format';

	let {
		referrals,
		note,
		demo = false
	}: { referrals: Referral[] | null; note?: string; demo?: boolean } = $props();

	const total = $derived((referrals ?? []).reduce((s, r) => s + r.visits, 0));
</script>

<section class="panel section" aria-labelledby="ref-title">
	<h2 id="ref-title">Referrals from AI assistants</h2>
	{#if referrals === null}
		<div class="empty panel-inset">
			<p class="title">Not tracked yet</p>
			<p class="body">{note ?? REFERRALS_NOTE}</p>
			<p class="body">
				Once it ships, visits from chatgpt.com, perplexity.ai, claude.ai, gemini.google.com and
				copilot.microsoft.com appear here next to the crawler activity that earned them.
			</p>
		</div>
	{:else if referrals.length === 0}
		<div class="empty panel-inset">
			<p class="title">No AI referrals in this range</p>
			<p class="body">No visits arrived from an AI assistant in the selected range.</p>
		</div>
	{:else}
		<div class="panel-inset table-wrap">
			<table class="data">
				<thead>
					<tr>
						<th>Assistant</th>
						<th>Referrer host</th>
						<th class="num">Visits</th>
						<th class="num">Share</th>
						<th>Trend</th>
					</tr>
				</thead>
				<tbody>
					{#each referrals as r (r.host)}
						<tr>
							<td>{r.assistant}</td>
							<td class="mono">{r.host}</td>
							<td class="num">{fmtNum(r.visits)}</td>
							<td class="num">{total === 0 ? 0 : Math.round((r.visits / total) * 1000) / 10}%</td>
							<td><Sparkline data={r.trend} width={80} height={18} /></td>
						</tr>
					{/each}
				</tbody>
			</table>
			{#if demo}
				<p class="hint">Demo data — live referral tracking arrives with SDK v0.2.</p>
			{/if}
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
