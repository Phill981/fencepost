<script lang="ts">
	import { AdminError, admin } from '$lib/admin/api';
	import { load } from '$lib/admin/state.svelte';
	import { isPlaceholder } from '$lib/legal/company';
	import { t } from '$lib/i18n';

	let keys: string[] = $state([]);
	let defaults: Record<string, string> = $state({});
	let values: Record<string, string> = $state({});
	let busy = $state(false);
	let message = $state('');
	let error = $state('');

	void load(admin.company()).then(
		(c) => {
			keys = c.keys;
			defaults = c.defaults;
			values = Object.fromEntries(c.keys.map((k) => [k, c.stored[k] ?? '']));
		},
		(e) => (error = e.message)
	);

	async function save(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		message = '';
		error = '';
		try {
			await load(admin.saveCompany(values));
			message = t('admin.companySaved');
		} catch (err) {
			error = err instanceof AdminError ? err.message : String(err);
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>{t('admin.navCompany')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navCompany')}</h1>
<p class="note-line">{t('admin.companyLede')}</p>

<section class="panel section">
	<form class="company" onsubmit={save}>
		{#each keys as k (k)}
			<label class="field">
				<span class="mono">{k}</span>
				<input class="input" bind:value={values[k]} placeholder={defaults[k]} maxlength="500" />
				{#if !values[k] && isPlaceholder(defaults[k] ?? '')}
					<small class="muted">{t('admin.stillPlaceholder')}</small>
				{/if}
			</label>
		{/each}
		<div>
			<button type="submit" class="btn btn-primary" disabled={busy}>{t('admin.save')}</button>
		</div>
		{#if message}<p role="status">{message}</p>{/if}
		{#if error}<p role="alert">{error}</p>{/if}
	</form>
</section>

<style>
	.company {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 12px 20px;
	}
	.company > div,
	.company > p {
		grid-column: 1 / -1;
	}
</style>
