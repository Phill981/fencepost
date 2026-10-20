<script lang="ts">
	import DataTable from '$lib/admin/DataTable.svelte';
	import { admin, type OrgRow } from '$lib/admin/api';
	import { count, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtDate } from '$lib/utils/format';

	const data = load(admin.orgs());

	const columns: Column<OrgRow>[] = [
		{ key: 'name', label: t('admin.name'), value: (o) => o.name },
		{ key: 'owner', label: t('admin.owner'), value: (o) => o.owner },
		{ key: 'plan', label: t('admin.plan'), value: (o) => o.plan },
		{ key: 'status', label: t('admin.subscription'), value: (o) => o.subscription_status },
		{ key: 'trial', label: t('admin.trialEnds'), value: (o) => o.trial_ends_at },
		{ key: 'country', label: t('admin.country'), value: (o) => o.country },
		{ key: 'sites', label: t('admin.sites'), value: (o) => o.sites, numeric: true },
		{ key: 'members', label: t('admin.members'), value: (o) => o.members, numeric: true },
		{
			key: 'usage',
			label: t('admin.requestsMonth'),
			value: (o) => o.decisions_month,
			numeric: true
		},
		{ key: 'created', label: t('admin.created'), value: (o) => o.created_at },
		{
			key: 'suspended',
			label: t('admin.suspended'),
			value: (o) => (o.suspended ? t('admin.yes') : '')
		}
	];
</script>

<svelte:head><title>{t('admin.navOrgs')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navOrgs')}</h1>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then d}
	<section class="panel section">
		{#if d.truncated}<p class="note-line">{t('admin.truncated')}</p>{/if}
		<DataTable
			{columns}
			rows={d.rows}
			name="orgs"
			label={t('admin.navOrgs')}
			key={(o) => o.id}
			sort={{ key: 'created', dir: 'desc' }}
		>
			{#snippet cell(o, c)}
				{#if c.key === 'name'}<a href={`/admin/orgs/${o.id}`}>{o.name}</a>
				{:else if c.key === 'created'}{fmtDate(o.created_at)}
				{:else if c.key === 'trial'}{o.trial_ends_at ? fmtDate(o.trial_ends_at) : ''}
				{:else if c.key === 'plan'}{o.plan}{#if o.plan_override_at}
						<span class="badge badge-ink">{t('admin.override')}</span>{/if}
				{:else if c.numeric}{count(c.value(o) as number)}
				{:else if c.key === 'suspended' && o.suspended}<span class="badge badge-block"
						>{t('admin.suspended')}</span
					>
				{:else}{c.value(o) ?? ''}{/if}
			{/snippet}
		</DataTable>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}
