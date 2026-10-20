<script lang="ts">
	import DataTable from './DataTable.svelte';
	import type { AuditEntry } from './api';
	import type { Column } from './format';
	import { t } from '$lib/i18n';
	import { fmtDateTime } from '$lib/utils/format';

	let { rows, name }: { rows: AuditEntry[]; name: string } = $props();

	const json = (v: unknown) => (v === null || v === undefined ? '' : JSON.stringify(v));
	const columns: Column<AuditEntry>[] = [
		{ key: 'at', label: t('admin.when'), value: (r) => r.at },
		{ key: 'actor', label: t('admin.actor'), value: (r) => r.actor },
		{ key: 'action', label: t('admin.action'), value: (r) => r.action },
		{ key: 'target', label: t('admin.target'), value: (r) => `${r.target_type}:${r.target_id}` },
		{ key: 'before', label: t('admin.before'), value: (r) => json(r.before) },
		{ key: 'after', label: t('admin.after'), value: (r) => json(r.after) },
		{ key: 'note', label: t('admin.note'), value: (r) => r.note }
	];
</script>

<DataTable
	{columns}
	{rows}
	{name}
	label={t('admin.navAudit')}
	key={(r) => r.id}
	sort={{ key: 'at', dir: 'desc' }}
>
	{#snippet cell(r, c)}
		{#if c.key === 'at'}{fmtDateTime(r.at)}
		{:else if c.key === 'before' || c.key === 'after'}<code class="json">{c.value(r)}</code>
		{:else if c.key === 'action'}<span class="mono">{r.action}</span>
		{:else}{c.value(r) ?? ''}{/if}
	{/snippet}
</DataTable>

<style>
	.json {
		font-size: var(--text-xs);
		word-break: break-all;
		max-width: 320px;
		display: inline-block;
	}
</style>
