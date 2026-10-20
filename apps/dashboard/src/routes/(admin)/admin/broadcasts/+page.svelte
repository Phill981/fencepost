<script lang="ts">
	import DataTable from '$lib/admin/DataTable.svelte';
	import { admin, type Broadcast } from '$lib/admin/api';
	import { count, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtDateTime } from '$lib/utils/format';

	const data = load(admin.broadcasts());
	const columns: Column<Broadcast>[] = [
		{ key: 'created', label: t('admin.when'), value: (b) => b.created_at },
		{ key: 'document', label: t('admin.document'), value: (b) => b.document },
		{ key: 'version', label: t('admin.version'), value: (b) => b.version },
		{ key: 'audience', label: t('admin.audience'), value: (b) => b.audience },
		{ key: 'status', label: t('admin.status'), value: (b) => b.status },
		{ key: 'total', label: t('admin.recipients'), value: (b) => b.total, numeric: true },
		{ key: 'sent', label: t('admin.sent'), value: (b) => b.counts?.sent ?? 0, numeric: true },
		{ key: 'failed', label: t('admin.failed'), value: (b) => b.counts?.failed ?? 0, numeric: true }
	];
</script>

<svelte:head><title>{t('admin.navBroadcasts')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navBroadcasts')}</h1>
<p class="note-line">{t('admin.broadcastsLede')}</p>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then d}
	<section class="panel section">
		<DataTable
			{columns}
			rows={d.rows}
			name="broadcasts"
			label={t('admin.navBroadcasts')}
			key={(b) => b.id}
			sort={{ key: 'created', dir: 'desc' }}
		>
			{#snippet cell(b, c)}
				{#if c.key === 'created'}<a href={`/admin/broadcasts/${b.id}`}
						>{fmtDateTime(b.created_at)}</a
					>
				{:else if c.numeric}{count(c.value(b) as number)}
				{:else}{c.value(b)}{/if}
			{/snippet}
		</DataTable>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}
