<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import Badge from '$lib/components/Badge.svelte';
	import Drawer from '$lib/components/Drawer.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import FlagButton from '$lib/components/FlagButton.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import {
		FLAG_COLORS,
		FLAG_CSS,
		FLAG_LABELS,
		clearFlag,
		cycleFlag,
		flags,
		setFlag,
		setNote
	} from '$lib/flags.svelte';
	import type { TrafficEntry } from '$lib/types';
	import { VERDICTS, VERDICT_LABELS } from '$lib/types';
	import { ui } from '$lib/ui.svelte';
	import { downloadCsv, toCsv } from '$lib/utils/csv';
	import { timeAgo } from '$lib/utils/format';
	import {
		applyFilters,
		buildQuery,
		parseFilters,
		sortRows,
		type SortKey,
		type TrafficFilters
	} from '$lib/utils/trafficFilters';

	let rows: TrafficEntry[] = $state([]);

	$effect(() => {
		api.traffic(ui.range).then((r) => (rows = r));
	});

	/* The URL is the single source of truth, so overview deep-links work and
	   filter state survives reload/share. */
	const filters = $derived(parseFilters(page.url.searchParams));

	function update(patch: Partial<TrafficFilters>) {
		const qs = buildQuery({ ...filters, ...patch });
		goto(qs ? `/traffic?${qs}` : '/traffic', {
			replaceState: true,
			keepFocus: true,
			noScroll: true
		});
	}

	function sortBy(key: SortKey) {
		if (filters.sort === key) {
			update({ dir: filters.dir === 'asc' ? 'desc' : 'asc' });
		} else {
			update({ sort: key, dir: key === 'ts' || key === 'score' ? 'desc' : 'asc' });
		}
	}

	const families = $derived([...new Set(rows.map((r) => r.family))].sort());
	const routes = $derived([...new Set(rows.map((r) => r.route))].sort());
	const countries = $derived([...new Set(rows.map((r) => r.country))].sort());

	const filtered = $derived(sortRows(applyFilters(rows, filters), filters.sort, filters.dir));

	let selected: TrafficEntry | null = $state(null);
	let drawerOpen = $state(false);

	function openRow(r: TrafficEntry) {
		selected = r;
		drawerOpen = true;
	}

	function exportCsv() {
		downloadCsv(
			`fencepost-traffic-${ui.range}.csv`,
			toCsv(filtered, [
				{ header: 'timestamp', value: (r) => r.ts },
				{ header: 'family', value: (r) => r.family },
				{ header: 'verdict', value: (r) => r.verdict },
				{ header: 'route', value: (r) => r.route },
				{ header: 'asn', value: (r) => r.asn },
				{ header: 'country', value: (r) => r.country },
				{ header: 'score', value: (r) => r.score },
				{ header: 'action', value: (r) => r.action },
				{ header: 'flag', value: (r) => flags[r.id]?.color ?? '' }
			])
		);
	}

	const COLS: Array<{ key: SortKey; label: string; num?: boolean }> = [
		{ key: 'ts', label: 'Seen' },
		{ key: 'family', label: 'Family' },
		{ key: 'verdict', label: 'Verdict' },
		{ key: 'route', label: 'Route' },
		{ key: 'country', label: 'Cty' },
		{ key: 'score', label: 'Score', num: true },
		{ key: 'action', label: 'Action' }
	];

	const hasFilters = $derived(
		!!(filters.family || filters.verdict || filters.route || filters.country || filters.q)
	);
</script>

<PageHeader title="Traffic">
	{#snippet action()}
		<button class="btn" onclick={exportCsv} disabled={filtered.length === 0}>Export CSV</button>
	{/snippet}
</PageHeader>

<div class="content p-6">
	<div class="filters">
		<input
			class="input mono"
			style="width: 240px;"
			type="search"
			placeholder="/ search route or ASN"
			data-search
			value={filters.q}
			oninput={(e) => update({ q: (e.currentTarget as HTMLInputElement).value })}
		/>
		<select
			class="input"
			aria-label="Family filter"
			value={filters.family}
			onchange={(e) => update({ family: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">all families</option>
			{#each families as f (f)}
				<option value={f}>{f}</option>
			{/each}
		</select>
		<select
			class="input"
			aria-label="Verdict filter"
			value={filters.verdict}
			onchange={(e) =>
				update({
					verdict: (e.currentTarget as HTMLSelectElement).value as TrafficFilters['verdict']
				})}
		>
			<option value="">all verdicts</option>
			{#each VERDICTS as v (v)}
				<option value={v}>{VERDICT_LABELS[v]}</option>
			{/each}
		</select>
		<select
			class="input mono"
			aria-label="Route filter"
			value={filters.route}
			onchange={(e) => update({ route: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">all routes</option>
			{#each routes as r (r)}
				<option value={r}>{r}</option>
			{/each}
		</select>
		<select
			class="input"
			aria-label="Country filter"
			value={filters.country}
			onchange={(e) => update({ country: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">all countries</option>
			{#each countries as c (c)}
				<option value={c}>{c}</option>
			{/each}
		</select>
		{#if hasFilters}
			<button
				class="btn"
				onclick={() => update({ family: '', verdict: '', route: '', country: '', q: '' })}
			>
				Clear
			</button>
		{/if}
		<small>{filtered.length} of {rows.length} sampled requests</small>
	</div>

	{#if rows.length === 0}
		<EmptyState
			title="No traffic recorded"
			body="Fencepost samples classified requests from your SDK. Install it to start seeing who is crawling you."
		/>
	{:else}
		<div class="panel-inset" style="overflow-x: auto;">
			<table class="data">
				<thead>
					<tr>
						<th aria-label="Flag"></th>
						{#each COLS as c (c.key)}
							<th
								class:num={c.num}
								aria-sort={filters.sort === c.key
									? filters.dir === 'asc'
										? 'ascending'
										: 'descending'
									: undefined}
							>
								<button type="button" class="th-sort" onclick={() => sortBy(c.key)}>
									{c.label}
									<span class="sort-mark" class:on={filters.sort === c.key}>
										{filters.sort === c.key ? (filters.dir === 'asc' ? '▲' : '▼') : '↕'}
									</span>
								</button>
							</th>
							{#if c.key === 'route'}
								<th>ASN</th>
							{/if}
							{#if c.key === 'score'}
								<th>Rate</th>
							{/if}
						{/each}
					</tr>
				</thead>
				<tbody>
					{#each filtered as r (r.id)}
						<tr
							class="clickable"
							class:active={selected?.id === r.id && drawerOpen}
							onclick={() => openRow(r)}
						>
							<td class="flag-cell">
								<!-- stopPropagation: flagging must not open the drawer -->
								<FlagButton
									color={flags[r.id]?.color ?? null}
									onclick={(e) => {
										e.stopPropagation();
										cycleFlag(r, ui.siteId);
									}}
								/>
							</td>
							<td class="mono">{timeAgo(r.ts)}</td>
							<td class="mono">{r.family}</td>
							<td><Badge verdict={r.verdict} /></td>
							<td class="mono">{r.route}</td>
							<td class="mono">{r.asn}</td>
							<td class="mono">{r.country}</td>
							<td class="num">{r.score.toFixed(2)}</td>
							<td><Sparkline data={r.sparkline} width={72} height={16} /></td>
							<td><Badge action={r.action} wouldHave={r.monitor} /></td>
						</tr>
					{:else}
						<tr>
							<td colspan="10" class="muted" style="text-align: center;">
								No sampled requests match these filters.
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	{/if}
</div>

<Drawer bind:open={drawerOpen} title={selected ? `${selected.family} · ${selected.route}` : ''}>
	{#if selected}
		<h2 style="margin-bottom: 8px;">Policy fired</h2>
		<p class="panel policy mono" class:monitor={selected.monitor}>
			{selected.policyFired}
			{#if selected.monitor}<span class="would-have">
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
					{#each selected.signals as s (s.name)}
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
			<dd>{selected.id}</dd>
			<dt>timestamp</dt>
			<dd>{selected.ts}</dd>
			<dt>verdict</dt>
			<dd>{selected.verdict}</dd>
			<dt>asn</dt>
			<dd>{selected.asn}</dd>
		</dl>

		<h2 style="margin: 16px 0 8px;">Flag for review</h2>
		<div class="flag-picker" role="group" aria-label="Flag color">
			{#each FLAG_COLORS as c (c)}
				<button
					type="button"
					class="flag-choice"
					class:active={flags[selected.id]?.color === c}
					style:--flag={FLAG_CSS[c]}
					onclick={() => setFlag(selected!, c, ui.siteId)}
				>
					<span class="dot"></span>
					{FLAG_LABELS[c]}
				</button>
			{/each}
			{#if flags[selected.id]}
				<button type="button" class="btn" onclick={() => clearFlag(selected!.id)}>Remove</button>
			{/if}
		</div>
		{#if flags[selected.id]}
			<textarea
				class="input flag-note"
				rows="3"
				placeholder="Why is this one worth a second look? (saved automatically)"
				value={flags[selected.id].note}
				oninput={(e) => setNote(selected!.id, (e.currentTarget as HTMLTextAreaElement).value)}
			></textarea>
		{/if}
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
	.th-sort {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		background: none;
		border: none;
		padding: 0;
		font: inherit;
		color: inherit;
		cursor: pointer;
	}
	.sort-mark {
		font-size: 9px;
		color: var(--rule);
	}
	.sort-mark.on {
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
	.flag-cell {
		width: 28px;
		padding-right: 0;
	}
	.flag-picker {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		align-items: center;
	}
	.flag-choice {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-xs);
		padding: 5px 10px;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		background: var(--bg-inset);
		color: var(--ink-2);
		cursor: pointer;
	}
	.flag-choice .dot {
		width: 9px;
		height: 9px;
		border-radius: 50%;
		background: var(--flag);
	}
	.flag-choice.active {
		border-color: var(--flag);
		color: var(--ink);
	}
	.flag-note {
		margin-top: 8px;
		width: 100%;
		resize: vertical;
		font-size: var(--text-sm);
	}
</style>
