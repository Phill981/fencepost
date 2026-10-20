<script lang="ts">
	import DataTable from '$lib/admin/DataTable.svelte';
	import { admin, type UserRow } from '$lib/admin/api';
	import type { Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtDate } from '$lib/utils/format';

	const data = load(admin.users());

	const yes = (b: boolean) => (b ? t('admin.yes') : '');
	const columns: Column<UserRow>[] = [
		{ key: 'email', label: t('admin.email'), value: (u) => u.email },
		{ key: 'name', label: t('admin.name'), value: (u) => u.name },
		{ key: 'orgs', label: t('admin.orgs'), value: (u) => u.orgs.map((o) => o.name).join(', ') },
		{ key: 'plan', label: t('admin.plan'), value: (u) => u.orgs.map((o) => o.plan).join(', ') },
		{ key: 'created', label: t('admin.signedUp'), value: (u) => u.created_at },
		{ key: 'seen', label: t('admin.lastSeen'), value: (u) => u.last_seen_at },
		{ key: 'admin', label: t('admin.isAdmin'), value: (u) => yes(u.is_admin) },
		{ key: 'mfa', label: t('admin.mfa'), value: (u) => yes(u.mfa_enabled) },
		{ key: 'suspended', label: t('admin.suspended'), value: (u) => yes(u.suspended) }
	];
</script>

<svelte:head><title>{t('admin.navUsers')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navUsers')}</h1>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then d}
	<section class="panel section">
		{#if d.truncated}<p class="note-line">{t('admin.truncated')}</p>{/if}
		<DataTable
			{columns}
			rows={d.rows}
			name="users"
			label={t('admin.navUsers')}
			key={(u) => u.id}
			sort={{ key: 'created', dir: 'desc' }}
		>
			{#snippet cell(u, c)}
				{#if c.key === 'email'}<a href={`/admin/users/${u.id}`}>{u.email}</a>
				{:else if c.key === 'created'}{fmtDate(u.created_at)}
				{:else if c.key === 'seen'}{u.last_seen_at ? fmtDate(u.last_seen_at) : '—'}
				{:else if c.key === 'suspended' && u.suspended}<span class="badge badge-block"
						>{t('admin.suspended')}</span
					>
				{:else}{c.value(u) ?? ''}{/if}
			{/snippet}
		</DataTable>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}
