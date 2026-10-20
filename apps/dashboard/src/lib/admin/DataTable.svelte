<script lang="ts" generics="T">
	/* The admin panel's table: search, sort by any column, paging, and CSV of
	   every matching row (not just the page). Rows are the full list the
	   control plane returned; everything here is client-side. */
	import { untrack, type Snippet } from 'svelte';
	import { t } from '$lib/i18n';
	import { downloadCsv, filterRows, pageOf, sortRows, toCsv, type Column } from './format';

	let {
		columns,
		rows,
		name,
		label,
		pageSize = 25,
		sort = undefined,
		cell,
		key
	}: {
		columns: Column<T>[];
		rows: T[];
		/** CSV file name (without .csv). */
		name: string;
		/** Accessible name of the table. */
		label: string;
		pageSize?: number;
		sort?: { key: string; dir: 'asc' | 'desc' };
		/** Custom rendering of a cell; falls back to the column's value. */
		cell?: Snippet<[T, Column<T>]>;
		key: (row: T) => string;
	} = $props();

	let query = $state('');
	// The initial sort only; the header buttons own it afterwards.
	const initial = untrack(() => sort);
	let sortKey = $state(initial?.key ?? '');
	let sortDir = $state<'asc' | 'desc'>(initial?.dir ?? 'asc');
	let page = $state(0);

	const filtered = $derived(filterRows(rows, columns, query));
	const sorted = $derived(
		sortRows(
			filtered,
			columns.find((c) => c.key === sortKey),
			sortDir
		)
	);
	const paged = $derived(pageOf(sorted, page, pageSize));

	$effect(() => {
		void query;
		page = 0;
	});

	function sortBy(c: Column<T>) {
		if (sortKey === c.key) sortDir = sortDir === 'asc' ? 'desc' : 'asc';
		else {
			sortKey = c.key;
			sortDir = c.numeric ? 'desc' : 'asc';
		}
	}

	function exportCsv() {
		downloadCsv(name, toCsv(columns, sorted));
	}
</script>

<div class="table-tools">
	<input
		class="input search"
		type="search"
		bind:value={query}
		placeholder={t('admin.search')}
		aria-label={t('admin.searchIn', { table: label })}
	/>
	<span class="muted count">{t('admin.rowsCount', { count: filtered.length })}</span>
	<button type="button" class="btn btn-sm" onclick={exportCsv}>{t('admin.exportCsv')}</button>
</div>
<div class="panel-inset scroll">
	<table class="data" aria-label={label}>
		<thead>
			<tr>
				{#each columns as c (c.key)}
					<th
						scope="col"
						class:num={c.numeric}
						aria-sort={sortKey === c.key
							? sortDir === 'asc'
								? 'ascending'
								: 'descending'
							: undefined}
					>
						<button type="button" class="sort" onclick={() => sortBy(c)}>
							{c.label}
							{#if sortKey === c.key}<span aria-hidden="true">{sortDir === 'asc' ? '↑' : '↓'}</span
								>{/if}
						</button>
					</th>
				{/each}
			</tr>
		</thead>
		<tbody>
			{#each paged.rows as row, i (`${key(row)}:${i}`)}
				<tr>
					{#each columns as c (c.key)}
						<td class:num={c.numeric} class:mono={c.numeric}>
							{#if cell}{@render cell(row, c)}{:else}{c.value(row) ?? '—'}{/if}
						</td>
					{/each}
				</tr>
			{:else}
				<tr><td colspan={columns.length} class="muted">{t('admin.noRows')}</td></tr>
			{/each}
		</tbody>
	</table>
</div>
{#if paged.pages > 1}
	<nav class="pager" aria-label={t('admin.pages', { table: label })}>
		<button type="button" class="btn btn-sm" disabled={page === 0} onclick={() => page--}
			>{t('admin.prev')}</button
		>
		<span class="muted">{t('admin.pageOf', { page: page + 1, pages: paged.pages })}</span>
		<button
			type="button"
			class="btn btn-sm"
			disabled={page >= paged.pages - 1}
			onclick={() => page++}>{t('admin.next')}</button
		>
	</nav>
{/if}

<style>
	.table-tools {
		display: flex;
		align-items: center;
		gap: 12px;
		margin-bottom: 10px;
	}
	.search {
		width: 280px;
	}
	.count {
		margin-left: auto;
		font-size: var(--text-sm);
	}
	.scroll {
		overflow-x: auto;
	}
	.sort {
		background: none;
		border: 0;
		padding: 0;
		font: inherit;
		color: inherit;
		cursor: pointer;
		display: inline-flex;
		gap: 4px;
	}
	th.num .sort {
		justify-content: flex-end;
		width: 100%;
	}
	.pager {
		display: flex;
		align-items: center;
		justify-content: flex-end;
		gap: 10px;
		margin-top: 10px;
		font-size: var(--text-sm);
	}
</style>
