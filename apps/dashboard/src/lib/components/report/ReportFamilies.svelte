<script lang="ts">
	import { shareWidth, type ReportFamily } from '$lib/api/report';
	import { t } from '$lib/i18n';

	let { families }: { families: ReportFamily[] } = $props();

	const maxPct = $derived(Math.max(1, ...families.map((f) => shareWidth(f))));
</script>

{#if families.length === 0}
	<p class="muted empty">{t('report.noFamilies')}</p>
{:else}
	<ol class="families">
		{#each families as f, i (f.name + f.operator)}
			<li>
				<span class="rank mono">{i + 1}</span>
				<span class="who">
					<span class="name mono">{f.name}</span>
					<span class="meta">{f.operator} · {f.purpose}</span>
				</span>
				<span class="track" aria-hidden="true">
					<span class="fill" style:width="{(shareWidth(f) / maxPct) * 100}%"></span>
				</span>
				<span class="pct mono">{f.text}</span>
			</li>
		{/each}
	</ol>
{/if}

<style>
	.families {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.families li {
		display: grid;
		grid-template-columns: 24px minmax(0, 1fr) minmax(60px, 160px) 56px;
		gap: 12px;
		align-items: center;
		padding: 8px 0;
		border-bottom: 1px solid var(--border);
	}
	.families li:last-child {
		border-bottom: none;
	}
	.rank {
		color: var(--ink-2);
		font-size: var(--text-xs);
	}
	.who {
		display: flex;
		flex-direction: column;
		min-width: 0;
	}
	.name {
		font-size: var(--text-sm);
		color: var(--ink);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.meta {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.track {
		display: block;
		height: 6px;
		border-radius: 2px;
		background: var(--bg-inset);
	}
	.fill {
		display: block;
		height: 100%;
		min-width: 2px;
		border-radius: 2px;
		background: var(--accent);
	}
	.pct {
		text-align: right;
		font-size: var(--text-sm);
	}
	.empty {
		padding: 12px 0;
	}
	@media (max-width: 480px) {
		.families li {
			grid-template-columns: 20px minmax(0, 1fr) 52px;
		}
		.track {
			display: none;
		}
	}
</style>
