<script lang="ts">
	import { onMount } from 'svelte';
	import { afterNavigate, goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import Logo from '$lib/components/Logo.svelte';
	import { AdminError, admin } from '$lib/admin/api';
	import { t } from '$lib/i18n';

	const token = page.url.searchParams.get('token') ?? '';
	let stage: 'redeeming' | 'code' | 'failed' = $state('redeeming');
	let message = $state('');
	let code = $state('');
	let busy = $state(false);

	async function redeem() {
		try {
			const res = await admin.verify(token);
			if (res.mfa_required) stage = 'code';
			else await goto('/admin', { replaceState: true });
		} catch (err) {
			stage = 'failed';
			message = err instanceof AdminError ? err.message : t('common.unreachable');
		}
	}

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		message = '';
		try {
			await admin.verifyMfa(code.trim());
			await goto('/admin', { replaceState: true });
		} catch (err) {
			message =
				err instanceof AdminError && err.status === 401
					? t('auth.expiredSession')
					: t('auth.badCode');
		} finally {
			busy = false;
		}
	}

	onMount(() => {
		if (!token) {
			stage = 'failed';
			message = t('auth.invalidBody');
			return;
		}
		void redeem();
	});
	afterNavigate(() => {
		if (page.url.searchParams.has('token')) replaceState('/admin/login/verify', {});
	});
</script>

<svelte:head><title>{t('admin.signInTitle')}</title></svelte:head>

<div class="panel auth-card" role={stage === 'failed' ? 'alert' : 'status'}>
	<Logo />
	{#if stage === 'redeeming'}
		<p class="muted">{t('admin.checking')}</p>
	{:else if stage === 'code'}
		<h1>{t('auth.twoFactor')}</h1>
		<p class="muted">{t('auth.twoFactorLede')}</p>
		<form onsubmit={submit}>
			<label class="field">
				<span>{t('auth.code')}</span>
				<input
					class="input mono"
					bind:value={code}
					autocomplete="one-time-code"
					required
					minlength="6"
					maxlength="32"
				/>
			</label>
			{#if message}<p role="alert">{message}</p>{/if}
			<button type="submit" class="btn btn-primary" disabled={busy}>{t('auth.signIn')}</button>
		</form>
	{:else}
		<h1>{t('auth.invalidTitle')}</h1>
		<p>{message}</p>
		<a class="btn btn-primary" href="/admin/login">{t('auth.newLink')}</a>
	{/if}
</div>
