<script lang="ts">
	import Badge from '$lib/components/Badge.svelte';
	import Drawer from '$lib/components/Drawer.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import FlagPicker from '$lib/components/FlagPicker.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import {
		allFlags,
		clearFlag,
		customFlags,
		flagDef,
		flags,
		type FlaggedRequest
	} from '$lib/flags.svelte';
	import { timeAgo } from '$lib/utils/format';

	let flagFilter: string = $state('');

	// Touch customFlags so chips re-render when a new group is created.
	const defs = $derived((customFlags.length, allFlags()));
	const list = $derived(
		Object.values(flags)
			.filter((f) => !flagFilter || f.color === flagFilter)
			.sort((a, b) => b.flaggedAt.localeCompare(a.flaggedAt))
	);
	// Built-in flags always show as chips; custom/orphaned ids only when in use.
	const chips = $derived.by(() => {
		const inUse = new Set(Object.values(flags).map((f) => f.color));
		const known = defs.filter((d) => d.builtin || inUse.has(d.id));
		const orphans = [...inUse].filter((id) => !defs.some((d) => d.id === id)).map(flagDef);
		return [...known, ...orphans].map((d) => ({
			...d,
			n: Object.values(flags).filter((f) => f.color === d.id).length
		}));
	});

	let selected: FlaggedRequest | null = $state(null);
	let drawerOpen = $state(false);

	function openRow(f: FlaggedRequest) {
		selected = f;
		drawerOpen = true;
	}
</script>

<PageHeader title="Flagged" showRange={false} />

<div class="content p-6">
	<div class="filters">
		<button
			type="button"
			class="chip"
			class:active={flagFilter === ''}
			onclick={() => (flagFilter = '')}
		>
			All ({Object.keys(flags).length})
		</button>
		{#each chips as c (c.id)}
			<button
				type="button"
				class="chip"
				class:active={flagFilter === c.id}
				style:--flag={c.css}
				onclick={() => (flagFilter = flagFilter === c.id ? '' : c.id)}
			>
				<span class="dot"></span>
				{c.label} ({c.n})
			</button>
		{/each}
	</div>

	{#if list.length === 0}
		<EmptyState
			title="Nothing flagged"
			body="Flag requests in the traffic view (the flag icon on each row, or inside the request drawer) and they collect here for later analysis. Flags survive reloads — this is your review queue."
		/>
	{:else}
		<div class="panel-inset" style="overflow-x: auto;">
			<table class="data">
				<thead>
					<tr>
						<th>Flag</th>
						<th>Flagged</th>
						<th>Seen</th>
						<th>Family</th>
						<th>Verdict</th>
						<th>Route</th>
						<th class="num">Score</th>
						<th>Note</th>
						<th></th>
					</tr>
				</thead>
				<tbody>
					{#each list as f (f.entry.id)}
						{@const def = flagDef(f.color)}
						<tr
							class="clickable"
							class:active={selected?.entry.id === f.entry.id && drawerOpen}
							onclick={() => openRow(f)}
						>
							<td>
								<span class="flag-chip" style:--flag={def.css}>
									<span class="dot"></span>
									{def.label}
								</span>
							</td>
							<td class="mono">{timeAgo(f.flaggedAt)}</td>
							<td class="mono">{timeAgo(f.entry.ts)}</td>
							<td class="mono">{f.entry.family}</td>
							<td><Badge verdict={f.entry.verdict} /></td>
							<td class="mono">{f.entry.route}</td>
							<td class="num">{f.entry.score.toFixed(2)}</td>
							<td class="note-cell" title={f.note}>{f.note || '—'}</td>
							<td>
								<button
									type="button"
									class="btn"
									onclick={(e) => {
										e.stopPropagation();
										clearFlag(f.entry.id);
									}}
								>
									Unflag
								</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</div>

<Drawer
	bind:open={drawerOpen}
	title={selected ? `${selected.entry.family} · ${selected.entry.route}` : ''}
>
	{#if selected}
		<h2 style="margin-bottom: 8px;">Policy fired</h2>
		<p class="panel policy mono" class:monitor={selected.entry.monitor}>
			{selected.entry.policyFired}
			{#if selected.entry.monitor}<span class="would-have">
					— monitor mode, request was allowed</span
				>{/if}
		</p>

		<h2 style="margin: 16px 0 8px;">Signals</h2>
		<div class="panel-inset">
			<table class="data">
				<thead>
					<tr><th>Signal</th><th>Value</th><th class="num">Weight</th></tr>
				</thead>
				<tbody>
					{#each selected.entry.signals as s (s.name)}
						<tr>
							<td class="mono">{s.name}</td>
							<td class="mono" style="white-space: normal;">{s.value}</td>
							<td class="num" style:color={s.weight > 0 ? 'var(--warn)' : 'var(--accent)'}>
								{s.weight > 0 ? '+' : ''}{s.weight.toFixed(2)}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>

		<dl class="meta mono">
			<dt>request id</dt>
			<dd>{selected.entry.id}</dd>
			<dt>timestamp</dt>
			<dd>{selected.entry.ts}</dd>
			<dt>verdict</dt>
			<dd>{selected.entry.verdict}</dd>
			<dt>asn</dt>
			<dd>{selected.entry.asn}</dd>
			<dt>country</dt>
			<dd>{selected.entry.country}</dd>
		</dl>

		<h2 style="margin: 16px 0 8px;">Flag</h2>
		<FlagPicker entry={selected.entry} onremove={() => (drawerOpen = false)} />
	{/if}
</Drawer>

<style>
	.filters {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 8px;
		margin-bottom: var(--gutter);
	}
	.chip,
	.flag-chip {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-xs);
	}
	.chip {
		padding: 5px 10px;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		background: var(--bg-inset);
		color: var(--ink-2);
		cursor: pointer;
	}
	.chip.active {
		border-color: var(--flag, var(--accent));
		color: var(--ink);
	}
	.dot {
		width: 9px;
		height: 9px;
		border-radius: 50%;
		background: var(--flag, var(--accent));
	}
	.note-cell {
		max-width: 220px;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		color: var(--ink-2);
	}
	.policy {
		padding: 8px 12px;
	}
	.meta {
		margin-top: 16px;
		font-size: var(--text-xs);
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 4px 16px;
	}
	.meta dt {
		color: var(--ink-2);
	}
</style>
