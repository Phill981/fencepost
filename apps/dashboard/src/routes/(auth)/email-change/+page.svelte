<script lang="ts">
	import { onMount } from 'svelte';
	import { afterNavigate, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane } from '$lib/api/auth';
	import { accountApi } from '$lib/api/account';
	import AuthShell from '$lib/components/auth/AuthShell.svelte';
	import { t, type MessageKey } from '$lib/i18n';

	/* The link from "Confirm your new email address": opened in the new
	   mailbox, maybe in a browser without a session — the token is the proof. */
	type Failure = 'expired' | 'used' | 'invalid' | 'taken' | 'unreachable';
	const token = page.url.searchParams.get('token') ?? '';

	let failure: Failure | null = $state(null);
	let done: string | null = $state(null);
	let signedIn = $state(false);

	const TITLE: Record<Failure, MessageKey> = {
		expired: 'acct.confirm.expired',
		used: 'acct.confirm.used',
		invalid: 'acct.confirm.invalid',
		taken: 'acct.confirm.taken',
		unreachable: 'auth.unreachableTitle'
	};

	async function confirm() {
		failure = null;
		if (!token || !hasControlPlane()) {
			failure = 'invalid';
			return;
		}
		try {
			done = (await accountApi.confirmEmailChange(token)).email;
			signedIn = await auth.hasSession().catch(() => false);
		} catch (err) {
			if (err instanceof ApiError && err.status === 0) failure = 'unreachable';
			else if (err instanceof ApiError && err.code === 'email_taken') failure = 'taken';
			else if (err instanceof ApiError && (err.code === 'expired' || err.code === 'used'))
				failure = err.code;
			else failure = 'invalid';
		}
	}

	onMount(() => {
		void confirm();
	});
	afterNavigate(() => {
		if (page.url.searchParams.has('token')) replaceState('/email-change', {});
	});
</script>

<svelte:head>
	<title>{t('acct.confirm.pageTitle')}</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<AuthShell variant="signin">
	<div class="panel form-card" role={failure ? 'alert' : 'status'}>
		{#if done}
			<h1>{t('acct.confirm.done', { email: done })}</h1>
			<p class="lede">{t('acct.confirm.doneBody')}</p>
			<div class="actions">
				{#if signedIn}
					<a class="btn btn-primary" href="/settings#email">{t('acct.confirm.toSettings')}</a>
				{:else}
					<a class="btn btn-primary" href="/login?email={encodeURIComponent(done)}"
						>{t('acct.confirm.toLogin')}</a
					>
				{/if}
			</div>
		{:else if failure}
			<h1>{t(TITLE[failure])}</h1>
			<p class="lede">
				{failure === 'unreachable' ? t('auth.unreachableBody') : t('acct.confirm.retry')}
			</p>
			<div class="actions">
				{#if failure === 'unreachable'}
					<button type="button" class="btn btn-primary" onclick={confirm}
						>{t('auth.tryAgain')}</button
					>
				{:else}
					<a class="btn btn-primary" href="/settings#email">{t('acct.confirm.toSettings')}</a>
				{/if}
			</div>
		{:else}
			<h1>{t('acct.confirm.working')}</h1>
			<p class="lede"><span class="spinner" aria-hidden="true"></span></p>
		{/if}
	</div>
</AuthShell>

<style>
	.actions {
		display: flex;
		gap: 8px;
		margin-top: 8px;
	}
	.actions a {
		text-decoration: none;
	}
	h1 {
		overflow-wrap: anywhere;
	}
</style>
