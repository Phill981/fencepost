<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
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
	import { fmtDec, timeAgo } from '$lib/utils/format';
	import { t } from '$lib/i18n';
	import { VERDICT_LABELS } from '$lib/types';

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

<PageHeader title={t('flagged.title')} showRange={false} />

<div class="content p-6">
	<div class="filters" role="group" aria-label={t('flagged.filters')}>
		<button
			type="button"
			class="chip"
			class:active={flagFilter === ''}
			aria-pressed={flagFilter === ''}
			onclick={() => (flagFilter = '')}
		>
			{t('flagged.all', { n: Object.keys(flags).length })}
		</button>
		{#each chips as c (c.id)}
			<button
				type="button"
				class="chip"
				class:active={flagFilter === c.id}
				aria-pressed={flagFilter === c.id}
				style:--flag={c.css}
				onclick={() => (flagFilter = flagFilter === c.id ? '' : c.id)}
			>
				<span class="dot"></span>
				{c.label} ({c.n})
			</button>
		{/each}
	</div>

	{#if list.length === 0}
		<EmptyState title={t('flagged.empty')} body={t('flagged.emptyBody')} />
	{:else}
		<div class="panel-inset" style="overflow-x: auto;" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('flagged.colFlag')}</th>
						<th>{t('flagged.colFlagged')}</th>
						<th>{t('flagged.colSeen')}</th>
						<th>{t('flagged.colFamily')}</th>
						<th>{t('flagged.colVerdict')}</th>
						<th>{t('flagged.colRoute')}</th>
						<th class="num">{t('flagged.colScore')}</th>
						<th>{t('flagged.colNote')}</th>
						<th><span class="sr-only">{t('flagged.colActions')}</span></th>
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
							<td class="mono">
								<button
									type="button"
									class="row-open"
									aria-label={t('traffic.openDetails', {
										family: f.entry.family,
										route: f.entry.route
									})}
									onclick={(e) => {
										e.stopPropagation();
										openRow(f);
									}}>{f.entry.family}</button
								>
							</td>
							<td><Badge verdict={f.entry.verdict} /></td>
							<td class="mono">{f.entry.route}</td>
							<td class="num">{fmtDec(f.entry.score, 2)}</td>
							<td class="note-cell" title={f.note}>{f.note || '—'}</td>
							<td>
								<button
									type="button"
									class="btn"
									aria-label={t('flagged.unflagFor', {
										family: f.entry.family,
										route: f.entry.route
									})}
									onclick={(e) => {
										e.stopPropagation();
										clearFlag(f.entry.id);
									}}
								>
									{t('flagged.unflag')}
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
		<h2 style="margin-bottom: 8px;">{t('traffic.policyFired')}</h2>
		<p class="panel policy mono" class:monitor={selected.entry.monitor}>
			{selected.entry.policyFired}
			{#if selected.entry.monitor}<span class="would-have">
					{t('traffic.monitorAllowed')}</span
				>{/if}
		</p>

		<h2 style="margin: 16px 0 8px;">{t('traffic.signals')}</h2>
		<div class="panel-inset">
			<table class="data">
				<thead>
					<tr>
						<th>{t('traffic.signal')}</th>
						<th>{t('traffic.value')}</th>
						<th class="num">{t('traffic.weight')}</th>
					</tr>
				</thead>
				<tbody>
					{#each selected.entry.signals as s (s.name)}
						<tr>
							<td class="mono">{s.name}</td>
							<td class="mono" style="white-space: normal;">{s.value}</td>
							<td class="num" style:color={s.weight > 0 ? 'var(--warn)' : 'var(--accent)'}>
								{s.weight > 0 ? '+' : ''}{fmtDec(s.weight, 2)}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>

		<dl class="meta mono">
			<dt>{t('traffic.requestId')}</dt>
			<dd>{selected.entry.id}</dd>
			<dt>{t('traffic.timestamp')}</dt>
			<dd>{selected.entry.ts}</dd>
			<dt>{t('traffic.verdict')}</dt>
			<dd>{VERDICT_LABELS[selected.entry.verdict]}</dd>
			<dt>{t('traffic.asn')}</dt>
			<dd>{selected.entry.asn}</dd>
			<dt>{t('flagged.country')}</dt>
			<dd>{selected.entry.country}</dd>
		</dl>

		<h2 style="margin: 16px 0 8px;">{t('flagged.flag')}</h2>
		<FlagPicker entry={selected.entry} onremove={() => (drawerOpen = false)} />
	{/if}
</Drawer>

<style>
	.row-open {
		font: inherit;
		color: inherit;
		background: none;
		border: none;
		padding: 0;
		cursor: pointer;
		text-align: left;
	}
	.row-open:hover {
		text-decoration: underline;
		text-decoration-color: var(--accent);
	}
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
		border: 1px solid var(--border);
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
