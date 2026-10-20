<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import SdkHeartbeat from '$lib/components/install/SdkHeartbeat.svelte';
	import {
		defaultDir,
		fmtDelta,
		fmtLastEvent,
		sortSites,
		type PortfolioSite,
		type SortDir,
		type SortKey
	} from '$lib/api/portfolio';
	import { fmtNum, fmtPct } from '$lib/utils/format';
	import { t, type MessageKey } from '$lib/i18n';

	let {
		sites,
		currentId,
		now = Date.now(),
		onselect
	}: {
		sites: PortfolioSite[];
		currentId?: string;
		now?: number;
		onselect: (site: PortfolioSite) => void;
	} = $props();

	let sortKey: SortKey = $state('requests');
	let sortDir: SortDir = $state('desc');
	const rows = $derived(sortSites(sites, sortKey, sortDir));

	function sortBy(key: SortKey) {
		if (key === sortKey) sortDir = sortDir === 'asc' ? 'desc' : 'asc';
		else {
			sortKey = key;
			sortDir = defaultDir(key);
		}
	}

	const COLS: Array<{ key: SortKey; label: MessageKey; num?: boolean }> = [
		{ key: 'name', label: 'portfolio.colSite' },
		{ key: 'mode', label: 'portfolio.colMode' },
		{ key: 'sdk', label: 'portfolio.colSdk' },
		{ key: 'requests', label: 'portfolio.colRequests', num: true },
		{ key: 'automatedPct', label: 'portfolio.colAutomated', num: true },
		{ key: 'blockedPct', label: 'portfolio.colBlocked', num: true },
		{ key: 'verifiedPct', label: 'portfolio.colVerified', num: true },
		{ key: 'requests', label: 'portfolio.colTrend' },
		{ key: 'topFamily', label: 'portfolio.colTopFamily' },
		{ key: 'alerts24h', label: 'portfolio.colAlerts', num: true },
		{ key: 'lastEvent', label: 'portfolio.colLastEvent' }
	];

	const ariaSort = (key: SortKey, label: MessageKey) =>
		label !== 'portfolio.colTrend' && key === sortKey
			? sortDir === 'asc'
				? 'ascending'
				: 'descending'
			: undefined;

	const deltaColor = (n: number, goodUp: boolean) =>
		n === 0 ? 'var(--ink-2)' : n > 0 === goodUp ? 'var(--accent)' : 'var(--warn)';

	function onkeydown(e: KeyboardEvent, site: PortfolioSite) {
		if (e.key === 'Enter' || e.key === ' ') {
			e.preventDefault();
			onselect(site);
		}
	}
</script>

<div class="panel-inset wrap" use:scrollRegion>
	<table class="data">
		<thead>
			<tr>
				{#each COLS as col (col.label)}
					<th class:num={col.num} aria-sort={ariaSort(col.key, col.label)}>
						{#if col.label === 'portfolio.colTrend'}
							{t(col.label)}
						{:else}
							<button type="button" class="sort" onclick={() => sortBy(col.key)}>
								{t(col.label)}
								{#if col.key === sortKey}<span aria-hidden="true"
										>{sortDir === 'asc' ? '↑' : '↓'}</span
									>{/if}
							</button>
						{/if}
					</th>
				{/each}
			</tr>
		</thead>
		<tbody>
			{#each rows as s (s.id)}
				<tr
					class="clickable"
					class:active={s.id === currentId}
					class:monitor-row={s.mode === 'monitor'}
					tabindex="0"
					aria-label={t('portfolio.open', { name: s.name })}
					onclick={() => onselect(s)}
					onkeydown={(e) => onkeydown(e, s)}
				>
					<td class="site">
						<div class="name">{s.name}</div>
						<div class="domain mono">
							{s.domains[0] ?? '—'}{#if s.domains.length > 1}&nbsp;+{s.domains.length - 1}{/if}
						</div>
					</td>
					<td>
						<span
							class="badge"
							class:badge-allow={s.mode === 'enforce'}
							class:monitor={s.mode === 'monitor'}
							>{s.mode === 'monitor'
								? t('portfolio.modeMonitor')
								: t('portfolio.modeEnforce')}</span
						>
						{#if s.status !== 'active'}<span class="status mono">{s.status}</span>{/if}
					</td>
					<td class="sdk">
						<SdkHeartbeat
							heartbeat={s.sdkHeartbeat ?? 'never'}
							lastSeen={s.sdkLastSeen ?? null}
							{now}
							showAge={false}
						/>
					</td>
					<td class="num">
						{fmtNum(s.requests)}
						<span class="delta" style:color={deltaColor(s.delta.requests, true)}
							>{fmtDelta(s.delta.requests, '%')}</span
						>
					</td>
					<td class="num">
						<span class="bar-cell">
							<span class="bar" aria-hidden="true"
								><span class="fill" style:width="{Math.min(100, s.automatedPct)}%"></span></span
							>
							{fmtPct(s.automatedPct)}
						</span>
					</td>
					<td class="num">
						{fmtPct(s.blockedPct)}
						{#if s.mode === 'monitor' && s.blocked > 0}<em class="would-have"
								>{t('common.wouldHave')}</em
							>{/if}
					</td>
					<td class="num">{fmtPct(s.verifiedPct)}</td>
					<td><Sparkline data={s.trend} width={88} height={20} /></td>
					<td class="mono">{s.topFamily ?? '—'}</td>
					<td class="num">
						{#if s.alerts24h > 0}
							<span class="badge badge-warn">{s.alerts24h}</span>
						{:else}
							<span class="muted">0</span>
						{/if}
					</td>
					<td class="mono muted" title={s.lastEvent ?? t('portfolio.noEvents')}
						>{fmtLastEvent(s.lastEvent, now)}</td
					>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.wrap {
		overflow-x: auto;
	}
	th button.sort {
		all: unset;
		cursor: pointer;
		display: inline-flex;
		gap: 4px;
	}
	th button.sort:focus-visible {
		outline: 2px solid var(--accent);
	}
	td.site {
		padding-top: 4px;
		padding-bottom: 4px;
		border-left: 2px solid transparent;
	}
	tr.monitor-row td.site {
		border-left: 2px dashed var(--ink-2);
	}
	.name {
		font-weight: 500;
	}
	.domain {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.delta {
		font-size: var(--text-xs);
		margin-left: 6px;
	}
	.bar-cell {
		display: inline-flex;
		align-items: center;
		gap: 8px;
	}
	.bar {
		width: 56px;
		height: 4px;
		background: var(--bg-panel);
		border-radius: 1px;
		overflow: hidden;
	}
	.fill {
		display: block;
		height: 100%;
		background: var(--ink-2);
	}
	.muted {
		color: var(--ink-2);
	}
	td.sdk {
		font-size: var(--text-xs);
	}
	.status {
		font-size: var(--text-xs);
		color: var(--warn);
		margin-left: 6px;
	}
	tr.clickable:focus-visible {
		outline: 2px solid var(--accent);
		outline-offset: -2px;
	}
</style>
