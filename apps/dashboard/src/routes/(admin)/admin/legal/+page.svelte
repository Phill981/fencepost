<script lang="ts">
	import { admin } from '$lib/admin/api';
	import { load } from '$lib/admin/state.svelte';
	import { t, type MessageKey } from '$lib/i18n';
	import { fmtDateTime, fmtInt } from '$lib/utils/format';

	const data = load(admin.legal());
	const NAME: Record<string, MessageKey> = {
		imprint: 'admin.docImprint',
		terms: 'admin.docTerms',
		privacy: 'admin.docPrivacy'
	};
</script>

<svelte:head><title>{t('admin.navDocuments')} — {t('admin.title')}</title></svelte:head>

<div class="head-row">
	<h1 class="page-title">{t('admin.navDocuments')}</h1>
	<a class="btn" href="/admin/company">{t('admin.navCompany')}</a>
</div>
<p class="note-line">{t('admin.legalLede')}</p>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then d}
	<section class="panel section">
		<table class="data" aria-label={t('admin.navDocuments')}>
			<thead>
				<tr>
					<th scope="col">{t('admin.document')}</th>
					<th scope="col">{t('admin.published')}</th>
					<th scope="col">{t('admin.when')}</th>
					<th scope="col">{t('admin.drafts')}</th>
					<th scope="col" class="num">{t('admin.consentsCurrent')}</th>
				</tr>
			</thead>
			<tbody>
				{#each d.documents as doc (doc.document)}
					<tr>
						<th scope="row"><a href={`/admin/legal/${doc.document}`}>{t(NAME[doc.document])}</a></th
						>
						<td class="mono"
							>{doc.version ?? '—'}{#if doc.material_change}
								<span class="badge badge-warn">{t('admin.material')}</span>{/if}</td
						>
						<td>{doc.published_at ? fmtDateTime(doc.published_at) : '—'}</td>
						<td>{doc.drafts.length ? doc.drafts.join(', ').toUpperCase() : '—'}</td>
						<td class="num mono">{doc.consents === null ? '—' : fmtInt(doc.consents)}</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}
