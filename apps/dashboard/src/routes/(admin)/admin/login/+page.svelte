<script lang="ts">
	import { goto } from '$app/navigation';
	import Logo from '$lib/components/Logo.svelte';
	import { AdminError, admin } from '$lib/admin/api';
	import { t } from '$lib/i18n';

	let email = $state('');
	let busy = $state(false);
	let sent = $state(false);
	let devLink = $state('');
	let error = $state('');

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		error = '';
		try {
			// `vite dev` (pnpm dev:split) only: a FENCEPOST_ADMIN_EMAILS address
			// goes straight to the dashboard. The control plane answers 404 for
			// anything else, and then the normal sign-in link follows.
			if (import.meta.env.DEV) {
				try {
					await admin.devLogin(email.trim());
					await goto('/admin');
					return;
				} catch (err) {
					if (!(err instanceof AdminError && err.status === 404)) throw err;
				}
			}
			const res = await admin.requestLink(email.trim());
			sent = true;
			devLink = res.dev_link ?? '';
		} catch (err) {
			error = err instanceof AdminError ? err.message : t('common.unreachable');
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>{t('admin.signInTitle')}</title></svelte:head>

<div class="panel auth-card">
	<Logo />
	{#if sent}
		<h1>{t('reg.inboxTitle')}</h1>
		<p>{t('admin.linkSent')}</p>
		{#if devLink}
			<a class="btn btn-primary dev" href={devLink}>{t('auth.openLink')}</a>
		{/if}
	{:else}
		<h1>{t('admin.signInTitle')}</h1>
		<p class="muted">{t('admin.signInLede')}</p>
		<form onsubmit={submit}>
			<label class="field">
				<span>{t('auth.workEmail')}</span>
				<input class="input" type="email" bind:value={email} required autocomplete="email" />
			</label>
			{#if error}<p role="alert">{error}</p>{/if}
			<button type="submit" class="btn btn-primary" disabled={busy}>{t('auth.sendLink')}</button>
		</form>
	{/if}
</div>

<style>
	.dev {
		border-style: dashed;
	}
</style>
