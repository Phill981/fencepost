<script lang="ts">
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
			const res = await admin.requestLink(email.trim());
			// `vite dev` (pnpm dev:split) only: the control plane hands back the
			// link when no mail goes out, so go straight to it instead of the
			// inbox step. Built bundles keep the explicit button.
			if (import.meta.env.DEV && res.dev_link) {
				location.assign(res.dev_link);
				return;
			}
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
