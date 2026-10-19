<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { untrack } from 'svelte';
	import { fetchTrafficPage, PAGE_SIZE } from '$lib/api/traffic';
	import {
		canonicalViewQuery,
		savedFiltersApi,
		NAME_MAX,
		type SavedView
	} from '$lib/api/savedFilters';
	import Badge from '$lib/components/Badge.svelte';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import Drawer from '$lib/components/Drawer.svelte';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import FlagMenu from '$lib/components/FlagMenu.svelte';
	import FlagPicker from '$lib/components/FlagPicker.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import Sparkline from '$lib/components/Sparkline.svelte';
	import { allFlags, customFlags, flagOf, flags } from '$lib/flags.svelte';
	import type { TrafficEntry } from '$lib/types';
	import { ACTIONS, ACTION_LABELS, VERDICTS, VERDICT_LABELS } from '$lib/types';
	import { ui } from '$lib/ui.svelte';
	import { downloadCsv, toCsv } from '$lib/utils/csv';
	import { fmtDec, fmtInt, timeAgo } from '$lib/utils/format';
	import { t, type MessageKey } from '$lib/i18n';
	import {
		apiQuery,
		appendPage,
		applyFilters,
		buildQuery,
		CLEARED,
		DEFAULT_FILTERS,
		filterChips,
		hasFilters as anyFilters,
		parseFilters,
		SERVER_SORTS,
		sortRows,
		totalLine,
		type SortKey,
		type TrafficFilters
	} from '$lib/utils/trafficFilters';

	/* The URL is the single source of truth, so overview deep-links, chart
	   drill-downs and saved views work and filter state survives reload/share. */
	const filters = $derived(parseFilters(page.url.searchParams));

	function update(patch: Partial<TrafficFilters>) {
		const qs = buildQuery({ ...filters, ...patch });
		goto(qs ? `/traffic?${qs}` : '/traffic', {
			replaceState: true,
			keepFocus: true,
			noScroll: true
		});
	}

	/* --- server-side filtered, cursor-paged rows ------------------------- */
	let rows: TrafficEntry[] = $state([]);
	let nextCursor: string | null = $state(null);
	let total = $state(0);
	let loading = $state(true);
	let loadingMore = $state(false);
	let demo = $state(false);
	let seq = 0;

	// Flags and client-only sorts never reach the server, so they never refetch.
	const serverKey = $derived(apiQuery({ ...filters, flag: '' }, ui.range));

	$effect(() => {
		void serverKey; // the only dependency: flags/client sorts never refetch
		const f = untrack(() => filters);
		const range = untrack(() => ui.range);
		const mine = ++seq;
		loading = true;
		fetchTrafficPage(f, range).then((p) => {
			if (mine !== seq) return; // a newer filter set won
			rows = p.rows;
			nextCursor = p.nextCursor;
			total = p.totalApprox;
			demo = !!p.demo;
			loading = false;
		});
	});

	async function loadMore() {
		if (!nextCursor || loadingMore) return;
		const mine = seq;
		loadingMore = true;
		const p = await fetchTrafficPage(filters, ui.range, nextCursor);
		loadingMore = false;
		if (mine !== seq) return; // filters changed meanwhile
		rows = appendPage(rows, p.rows);
		nextCursor = p.nextCursor;
	}

	/* --- free text: debounced into the URL (300 ms) ---------------------- */
	let qText = $state('');
	let qTimer: ReturnType<typeof setTimeout> | null = null;
	$effect(() => {
		const q = filters.q;
		if (qTimer === null) qText = q; // never clobber what is being typed
	});
	function onSearchInput(value: string) {
		qText = value;
		if (qTimer !== null) clearTimeout(qTimer);
		qTimer = setTimeout(() => {
			qTimer = null;
			update({ q: qText.trim() });
		}, 300);
	}

	function sortBy(key: SortKey) {
		if (filters.sort === key) {
			update({ dir: filters.dir === 'asc' ? 'desc' : 'asc' });
		} else {
			update({ sort: key, dir: key === 'ts' || key === 'score' ? 'desc' : 'asc' });
		}
	}

	/** dropdown options from the loaded rows, always including the active value */
	function optionsOf(values: string[], current: string): string[] {
		return [...new Set(current ? [...values, current] : values)].sort();
	}
	const families = $derived(
		optionsOf(
			rows.map((r) => r.family),
			filters.family
		)
	);
	const routes = $derived(
		optionsOf(
			rows.map((r) => r.route),
			filters.route
		)
	);
	const countries = $derived(
		optionsOf(
			rows.map((r) => r.country),
			filters.country
		)
	);
	const asns = $derived(
		optionsOf(
			rows.map((r) => r.asn.split(' ')[0]),
			filters.asn
		)
	);

	/* Rows arrive filtered and (for server sorts) ordered; flags filter and
	   family/class sorts apply within the loaded rows. */
	const filtered = $derived.by(() => {
		void Object.keys(flags).length;
		const flagged = filters.flag
			? applyFilters(rows, { ...DEFAULT_FILTERS, flag: filters.flag }, flagOf)
			: rows;
		return SERVER_SORTS.includes(filters.sort)
			? flagged
			: sortRows(flagged, filters.sort, filters.dir);
	});
	const flagDefs = $derived((customFlags.length, allFlags()));
	const chips = $derived(filterChips(filters, (v) => VERDICT_LABELS[v]));
	const singleCls = $derived(filters.cls.length === 1 ? filters.cls[0] : '');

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
				{
					header: 'flag',
					value: (r) =>
						flags[r.id]
							? (flagDefs.find((d) => d.id === flags[r.id].color)?.label ?? flags[r.id].color)
							: ''
				}
			])
		);
	}

	const COLS: Array<{ key: SortKey; label: MessageKey; num?: boolean }> = [
		{ key: 'ts', label: 'traffic.colSeen' },
		{ key: 'family', label: 'traffic.colFamily' },
		{ key: 'verdict', label: 'traffic.colVerdict' },
		{ key: 'route', label: 'traffic.colRoute' },
		{ key: 'country', label: 'traffic.colCountry' },
		{ key: 'score', label: 'traffic.colScore', num: true },
		{ key: 'action', label: 'traffic.colAction' }
	];

	const hasFilters = $derived(anyFilters(filters));

	/* --- saved views ------------------------------------------------------ */
	let views: SavedView[] = $state([]);
	let saving = $state(false);
	let viewName = $state('');
	let viewError = $state('');
	let confirmDelete = $state(false);

	$effect(() => {
		void ui.siteId;
		savedFiltersApi.list().then((v) => (views = v));
	});

	const currentView = $derived.by(() => {
		const q = canonicalViewQuery(buildQuery(filters));
		return q ? (views.find((v) => canonicalViewQuery(v.query) === q) ?? null) : null;
	});

	function openView(id: string) {
		const v = views.find((x) => x.id === id);
		confirmDelete = false;
		if (v) goto(v.query ? `/traffic?${v.query}` : '/traffic', { keepFocus: true, noScroll: true });
	}

	async function saveView(e: SubmitEvent) {
		e.preventDefault();
		viewError = '';
		try {
			const v = await savedFiltersApi.create(viewName, buildQuery(filters));
			views = [...views, v].sort((a, b) =>
				a.name.toLowerCase().localeCompare(b.name.toLowerCase())
			);
			saving = false;
			viewName = '';
		} catch (err) {
			viewError = err instanceof Error ? err.message : t('traffic.saveFailed');
		}
	}

	async function deleteView() {
		const v = currentView;
		confirmDelete = false;
		if (!v) return;
		viewError = '';
		try {
			await savedFiltersApi.remove(v.id);
			views = views.filter((x) => x.id !== v.id);
		} catch (err) {
			viewError = err instanceof Error ? err.message : t('traffic.deleteFailed');
		}
	}
</script>

<PageHeader title={t('traffic.title')}>
	{#snippet action()}
		<button class="btn" onclick={exportCsv} disabled={filtered.length === 0}
			>{t('traffic.exportCsv')}</button
		>
	{/snippet}
</PageHeader>

<div class="content p-6">
	<div class="views">
		<select
			class="input"
			aria-label={t('traffic.savedViews')}
			value={currentView?.id ?? ''}
			onchange={(e) => openView((e.currentTarget as HTMLSelectElement).value)}
		>
			<option value=""
				>{views.length ? t('traffic.savedViewsPlaceholder') : t('traffic.noSavedViews')}</option
			>
			{#each views as v (v.id)}
				<option value={v.id}>{v.name}</option>
			{/each}
		</select>
		{#if saving}
			<form class="save-form" onsubmit={saveView}>
				<input
					class="input"
					style="width: 220px;"
					aria-label={t('traffic.viewName')}
					placeholder={t('traffic.viewNamePlaceholder')}
					maxlength={NAME_MAX}
					bind:value={viewName}
				/>
				<button class="btn btn-primary" type="submit" disabled={!viewName.trim()}
					>{t('common.save')}</button
				>
				<button
					class="btn"
					type="button"
					onclick={() => {
						saving = false;
						viewError = '';
					}}>{t('common.cancel')}</button
				>
			</form>
		{:else}
			<button
				class="btn"
				onclick={() => {
					saving = true;
					confirmDelete = false;
				}}
				disabled={!hasFilters && filters.sort === 'ts' && filters.dir === 'desc'}
				>{t('traffic.saveView')}</button
			>
			{#if currentView}
				<button class="btn" onclick={() => (confirmDelete = true)}>{t('traffic.deleteView')}</button
				>
			{/if}
		{/if}
		{#if viewError}<small class="error" role="alert">{viewError}</small>{/if}
	</div>
	{#if confirmDelete && currentView}
		<div style="margin-bottom: var(--gutter);">
			<ConfirmLine
				summary={t('traffic.confirmDelete', { name: currentView.name })}
				confirmLabel={t('traffic.deleteView')}
				danger
				onconfirm={deleteView}
				oncancel={() => (confirmDelete = false)}
			/>
		</div>
	{/if}

	<div class="filters">
		<input
			class="input mono"
			style="width: 240px;"
			type="search"
			placeholder={t('traffic.searchPlaceholder')}
			aria-label={t('traffic.search')}
			aria-keyshortcuts="/"
			data-search
			value={qText}
			oninput={(e) => onSearchInput((e.currentTarget as HTMLInputElement).value)}
		/>
		<select
			class="input"
			aria-label={t('traffic.familyFilter')}
			value={filters.family}
			onchange={(e) => update({ family: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">{t('traffic.allFamilies')}</option>
			{#each families as f (f)}
				<option value={f}>{f}</option>
			{/each}
		</select>
		<select
			class="input"
			aria-label={t('traffic.classFilter')}
			value={singleCls}
			onchange={(e) => {
				const v = (e.currentTarget as HTMLSelectElement).value;
				update({ cls: v ? [v as TrafficFilters['cls'][number]] : [] });
			}}
		>
			<option value=""
				>{filters.cls.length > 1 ? t('traffic.severalClasses') : t('traffic.allClasses')}</option
			>
			{#each VERDICTS as v (v)}
				<option value={v}>{VERDICT_LABELS[v]}</option>
			{/each}
		</select>
		<select
			class="input"
			aria-label={t('traffic.actionFilter')}
			value={filters.verdict}
			onchange={(e) =>
				update({
					verdict: (e.currentTarget as HTMLSelectElement).value as TrafficFilters['verdict']
				})}
		>
			<option value="">{t('traffic.allActions')}</option>
			{#each ACTIONS as a (a)}
				<option value={a}>{ACTION_LABELS[a]}</option>
			{/each}
		</select>
		<select
			class="input mono"
			aria-label={t('traffic.routeFilter')}
			value={filters.route}
			onchange={(e) => update({ route: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">{t('traffic.allRoutes')}</option>
			{#each routes as r (r)}
				<option value={r}>{r}</option>
			{/each}
		</select>
		<select
			class="input"
			aria-label={t('traffic.countryFilter')}
			value={filters.country}
			onchange={(e) => update({ country: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">{t('traffic.allCountries')}</option>
			{#each countries as c (c)}
				<option value={c}>{c}</option>
			{/each}
		</select>
		<select
			class="input mono"
			aria-label={t('traffic.asnFilter')}
			value={filters.asn}
			onchange={(e) => update({ asn: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">{t('traffic.allAsns')}</option>
			{#each asns as a (a)}
				<option value={a}>{a}</option>
			{/each}
		</select>
		<select
			class="input"
			aria-label={t('traffic.flagFilter')}
			value={filters.flag}
			onchange={(e) => update({ flag: (e.currentTarget as HTMLSelectElement).value })}
		>
			<option value="">{t('traffic.allFlags')}</option>
			<option value="any">{t('traffic.anyFlag')}</option>
			<option value="none">{t('traffic.notFlagged')}</option>
			{#each flagDefs as d (d.id)}
				<option value={d.id}>⚑ {d.label}</option>
			{/each}
		</select>
		{#if hasFilters}
			<button
				class="btn"
				onclick={() => {
					if (qTimer !== null) clearTimeout(qTimer);
					qTimer = null;
					qText = '';
					update(CLEARED);
				}}
			>
				{t('traffic.clear')}
			</button>
		{/if}
	</div>

	{#if chips.length}
		<div class="chips" role="group" aria-label={t('traffic.activeFilters')}>
			{#each chips as c (c.key)}
				<button
					type="button"
					class="chip mono"
					aria-label={t('traffic.removeFilter', { label: c.label })}
					onclick={() => update(c.clear)}
				>
					{c.label} <span aria-hidden="true">×</span>
				</button>
			{/each}
		</div>
	{/if}

	<p class="total mono" aria-live="polite">
		{#if loading}
			{t('traffic.loading')}
		{:else}
			{t('traffic.totalIn', {
				total: totalLine(total),
				range: ui.range,
				shown: fmtInt(filtered.length)
			})}
			{#if demo}<span class="demo">{t('traffic.demoData')}</span>{/if}
		{/if}
	</p>

	{#if !loading && rows.length === 0 && !hasFilters}
		<EmptyState title={t('traffic.noTraffic')} body={t('traffic.noTrafficBody')} />
	{:else}
		<div class="panel-inset" style="overflow-x: auto;" use:scrollRegion data-tour="traffic-table">
			<table class="data">
				<caption class="sr-only">{t('traffic.title')}</caption>
				<thead>
					<tr>
						<th><span class="sr-only">{t('traffic.colFlag')}</span></th>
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
									{#if c.key === 'country'}<abbr title={t('traffic.colCountryLong')}
											>{t(c.label)}</abbr
										>{:else}{t(c.label)}{/if}
									<span class="sort-mark" class:on={filters.sort === c.key} aria-hidden="true">
										{filters.sort === c.key ? (filters.dir === 'asc' ? '▲' : '▼') : '↕'}
									</span>
								</button>
							</th>
							{#if c.key === 'route'}
								<th>{t('traffic.colAsn')}</th>
							{/if}
							{#if c.key === 'score'}
								<th>{t('traffic.colRate')}</th>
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
								<FlagMenu entry={r} />
							</td>
							<td class="mono">{timeAgo(r.ts)}</td>
							<td class="mono">
								<button
									type="button"
									class="row-open"
									aria-label={t('traffic.openDetails', { family: r.family, route: r.route })}
									onclick={(e) => {
										e.stopPropagation();
										openRow(r);
									}}>{r.family}</button
								>
							</td>
							<td><Badge verdict={r.verdict} /></td>
							<td class="mono">{r.route}</td>
							<td class="mono">{r.asn}</td>
							<td class="mono">{r.country}</td>
							<td class="num">{fmtDec(r.score, 2)}</td>
							<td><Sparkline data={r.sparkline} width={72} height={16} /></td>
							<td><Badge action={r.action} wouldHave={r.monitor} /></td>
						</tr>
					{:else}
						<tr>
							<td colspan="10" class="muted" style="text-align: center;">
								{loading ? t('common.loading') : t('traffic.noMatch')}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if nextCursor}
			<div class="more">
				<button class="btn" onclick={loadMore} disabled={loadingMore}>
					{loadingMore ? t('common.loading') : t('traffic.loadMore', { n: PAGE_SIZE })}
				</button>
			</div>
		{/if}
	{/if}
</div>

<Drawer bind:open={drawerOpen} title={selected ? `${selected.family} · ${selected.route}` : ''}>
	{#if selected}
		<h2 style="margin-bottom: 8px;">{t('traffic.policyFired')}</h2>
		<p class="panel policy mono" class:monitor={selected.monitor}>
			{selected.policyFired}
			{#if selected.monitor}<span class="would-have"> {t('traffic.monitorAllowed')}</span>{/if}
		</p>

		<h2 style="margin: 16px 0 8px;">{t('traffic.signals')}</h2>
		<div class="panel-inset" style="overflow-x: auto;" use:scrollRegion>
			<table class="data">
				<thead>
					<tr>
						<th>{t('traffic.signal')}</th>
						<th>{t('traffic.value')}</th>
						<th class="num">{t('traffic.weight')}</th>
					</tr>
				</thead>
				<tbody>
					{#each selected.signals as s (s.name)}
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
			<dd>{selected.id}</dd>
			<dt>{t('traffic.timestamp')}</dt>
			<dd>{selected.ts}</dd>
			<dt>{t('traffic.verdict')}</dt>
			<dd>{VERDICT_LABELS[selected.verdict]}</dd>
			<dt>{t('traffic.asn')}</dt>
			<dd>{selected.asn}</dd>
		</dl>

		<h2 style="margin: 16px 0 8px;">{t('traffic.flagForReview')}</h2>
		<FlagPicker entry={selected} />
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
	.views {
		display: flex;
		align-items: center;
		flex-wrap: wrap;
		gap: 8px;
		margin-bottom: 8px;
	}
	.save-form {
		display: inline-flex;
		gap: 8px;
		align-items: center;
	}
	.error {
		color: var(--warn);
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		margin: -4px 0 var(--gutter);
	}
	.chip {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		height: 22px;
		padding: 0 8px;
		font-size: var(--text-xs);
		color: var(--ink);
		background: var(--bg-inset);
		border: 1px solid var(--rule);
		border-radius: 11px;
		cursor: pointer;
	}
	.chip:hover {
		border-color: var(--ink-2);
	}
	.total {
		margin: 0 0 8px;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.demo {
		margin-left: 6px;
		padding: 0 4px;
		border: 1px solid var(--rule);
		border-radius: 2px;
	}
	.more {
		display: flex;
		justify-content: center;
		margin-top: var(--gutter);
	}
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
	.meta dd {
		margin: 0;
		min-width: 0;
		overflow-wrap: anywhere;
	}
	.flag-cell {
		width: 28px;
		padding-right: 0;
	}
</style>
