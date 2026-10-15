<script lang="ts">
	/**
	 * Site vs consenting cohort, one row per share. Pure (no fetching) so the
	 * states are unit-testable with svelte/server.
	 *
	 * Track: the p25–p75 band is "typical", the tick is the cohort median and
	 * the dot is this site.
	 */
	import { fmtShare, percentilePhrase, trackScale, type BenchmarksView } from '$lib/api/benchmarks';

	let { view }: { view: BenchmarksView } = $props();
</script>

{#if !view.available}
	<div class="unavailable panel-inset" data-state="unavailable">
		<p class="title">
			{view.consent ? 'Not enough data to compare yet' : 'Benchmarks are off for your org'}
		</p>
		<p class="muted">{view.reason}</p>
		{#if !view.consent}
			<a href="/settings#benchmarks" class="btn" style="text-decoration: none;"
				>Benchmark settings</a
			>
		{:else}
			<p class="muted small">
				Numbers appear once at least {view.minSites ?? 5} sites from 3 or more organizations share anonymized
				aggregates. Nothing is estimated in the meantime.
			</p>
		{/if}
	</div>
{:else}
	<div data-state="available">
		<p class="muted cohort">
			vs <strong>{view.cohort.label}</strong> · {view.cohort.size} · {view.range}
		</p>
		<ul class="metrics">
			{#each view.metrics as m (m.key)}
				{@const x = trackScale(m)}
				<li class="metric">
					<div class="head">
						<span class="label">{m.label}</span>
						<span class="mono value">
							you <strong>{fmtShare(m.site)}</strong>
							<span class="muted">· median {fmtShare(m.median)}</span>
						</span>
					</div>
					<div
						class="track"
						role="img"
						aria-label={`${m.label}: you ${fmtShare(m.site)}, cohort median ${fmtShare(m.median)}, typical ${fmtShare(m.p25)}–${fmtShare(m.p75)}`}
					>
						<span class="band" style:left="{x(m.p25)}%" style:width="{x(m.p75) - x(m.p25)}%"></span>
						<span class="median" style:left="{x(m.median)}%"></span>
						{#if m.site !== null}
							<span class="you" style:left="{x(m.site)}%"></span>
						{/if}
					</div>
					<p class="muted small">
						Typical {fmtShare(m.p25)}–{fmtShare(m.p75)} · {percentilePhrase(m.percentile)}
					</p>
				</li>
			{/each}
		</ul>
	</div>
{/if}

<style>
	.unavailable {
		padding: 12px 14px;
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 6px;
	}
	.title {
		font-weight: 600;
	}
	.small {
		font-size: var(--text-xs);
	}
	.cohort {
		margin-bottom: 10px;
		font-size: var(--text-sm);
	}
	.metrics {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
		gap: 14px var(--gutter);
	}
	.head {
		display: flex;
		justify-content: space-between;
		gap: 8px;
		font-size: var(--text-sm);
		margin-bottom: 6px;
	}
	.value {
		font-size: var(--text-xs);
		white-space: nowrap;
	}
	.track {
		position: relative;
		display: block;
		height: 8px;
		border-radius: 4px;
		background: var(--bg-panel);
		margin-bottom: 4px;
	}
	.band {
		position: absolute;
		top: 0;
		bottom: 0;
		border-radius: 4px;
		background: var(--cat-4);
		opacity: 0.35;
	}
	.median {
		position: absolute;
		top: -2px;
		bottom: -2px;
		width: 2px;
		margin-left: -1px;
		background: var(--ink-2);
	}
	.you {
		position: absolute;
		top: 50%;
		width: 10px;
		height: 10px;
		margin: -5px 0 0 -5px;
		border-radius: 50%;
		background: var(--accent);
		border: 2px solid var(--bg-inset);
	}
</style>
