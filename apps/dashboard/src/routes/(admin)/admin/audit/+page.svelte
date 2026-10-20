<script lang="ts">
	import AuditTable from '$lib/admin/AuditTable.svelte';
	import { admin } from '$lib/admin/api';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';

	const data = load(admin.audit());
</script>

<svelte:head><title>{t('admin.navAudit')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navAudit')}</h1>
<p class="note-line">{t('admin.auditLede')}</p>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then d}
	<section class="panel section">
		<AuditTable rows={d.rows} name="admin-audit" />
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}
