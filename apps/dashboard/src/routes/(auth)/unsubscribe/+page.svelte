<script lang="ts">
	import { onMount } from 'svelte';
	import { replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth } from '$lib/api/auth';
	import { t } from '$lib/i18n';

	/* Landing page of a notification email's unsubscribe link (opened by a
	   person; mail providers POST one-click directly). Asks once, then posts. */
	const token = page.url.searchParams.get('token') ?? '';
	let view: 'ask' | 'done' | 'invalid' = $state(token ? 'ask' : 'invalid');
	let busy = $state(false);
	let error = $state('');

	onMount(() => {
		if (token) replaceState('/unsubscribe', {});
	});

	async function confirm() {
		busy = true;
		error = '';
		try {
			await auth.unsubscribe(token);
			view = 'done';
		} catch (e) {
			if (e instanceof ApiError && e.status === 400) view = 'invalid';
			else error = e instanceof ApiError ? e.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>{t('unsub.pageTitle')}</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<div class="panel auth-card" role={view === 'invalid' ? 'alert' : 'status'}>
	{#if view === 'done'}
		<h1>{t('unsub.done')}</h1>
		<p class="lede">{t('unsub.doneBody')}</p>
	{:else if view === 'invalid'}
		<h1>{t('unsub.invalid')}</h1>
	{:else}
		<h1>{t('unsub.title')}</h1>
		<p class="lede">{t('unsub.lede')}</p>
		{#if error}<p class="error" role="alert">{error}</p>{/if}
		<button type="button" class="btn btn-primary" disabled={busy} onclick={confirm}
			>{t('unsub.confirm')}</button
		>
	{/if}
</div>
