<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane, type AuthConfig } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';
	import AuthShell from '$lib/components/auth/AuthShell.svelte';
	import CheckInbox from '$lib/components/auth/CheckInbox.svelte';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { emailProblem, normalizeEmail } from '$lib/signup/validate';
	import { t } from '$lib/i18n';

	const next = $derived(safeNext(page.url.searchParams.get('next')));
	/* Settings → Delete my account lands here. */
	const deleted = page.url.searchParams.get('deleted') === '1';

	let config = $state<AuthConfig | null>(null);
	let unreachable = $state(false);
	let email = $state(page.url.searchParams.get('email') ?? '');
	let touched = $state(false);
	let busy = $state(false);
	let error = $state('');
	let sent: { email: string; devLink: string | null } | null = $state(null);
	let emailInput: HTMLInputElement | undefined = $state();

	$effect(() => {
		if (!hasControlPlane()) return;
		auth
			.config()
			.then(async (c) => {
				config = c;
				const me = await auth.me().catch(() => null);
				if (me) goto(next, { replaceState: true });
			})
			.catch(() => (unreachable = true));
	});

	const problem = $derived(emailProblem(email, false));
	const emailError = $derived.by(() => {
		if (!touched || !problem) return null;
		return problem === 'required' ? t('reg.err.emailRequired') : t('reg.err.emailInvalid');
	});

	async function submit(e?: SubmitEvent) {
		e?.preventDefault();
		touched = true;
		error = '';
		if (problem) {
			emailInput?.focus();
			return;
		}
		busy = true;
		try {
			const address = normalizeEmail(email);
			const res = await auth.requestLink(address, next);
			sent = { email: address, devLink: res.dev_link ?? null };
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	async function resend() {
		if (!sent) return;
		const res = await auth.requestLink(sent.email, next);
		sent = { ...sent, devLink: res.dev_link ?? null };
	}
</script>

<svelte:head>
	<title>{t('auth.signInTitle')}</title>
</svelte:head>

<AuthShell variant="signin">
	<div class="panel form-card">
		{#if sent}
			<CheckInbox
				email={sent.email}
				devLink={sent.devLink}
				{config}
				onresend={resend}
				onreset={() => {
					sent = null;
					queueMicrotask(() => emailInput?.focus());
				}}
			/>
		{:else}
			{#if deleted}
				<div class="deleted" role="status">
					<strong>{t('acct.delete.done')}</strong>
					{t('acct.delete.doneBody')}
				</div>
			{/if}
			<h1>{t('auth.signIn')}</h1>
			<p class="lede">{t('auth.signInLede')}</p>

			{#if !hasControlPlane()}
				<p class="note">
					{t('gate.notConfigured1')}<span class="mono">PUBLIC_CONTROL_URL</span>{t(
						'gate.notConfigured2'
					)}
				</p>
			{:else}
				{#if unreachable}
					<p class="error" role="alert">{t('auth.unreachable')}</p>
				{/if}
				<form onsubmit={submit} novalidate>
					<FormField id="login-email" label={t('auth.workEmail')} error={emailError}>
						<input
							bind:this={emailInput}
							id="login-email"
							class="input"
							type="email"
							name="email"
							autocomplete="email"
							required
							bind:value={email}
							onblur={() => (touched = email.trim() !== '' || touched)}
							aria-invalid={!!emailError}
							aria-describedby={describedBy('login-email', null, emailError)}
							placeholder={t('auth.emailPlaceholder')}
						/>
					</FormField>
					{#if error}<p class="error" role="alert">{error}</p>{/if}
					<button class="btn btn-primary btn-block" type="submit" disabled={busy}>
						{#if busy}<span class="spinner" aria-hidden="true"></span>{t('auth.sending')}{:else}{t(
								'auth.sendLink'
							)}{/if}
					</button>
				</form>

				{#if config?.github}
					<div class="divider">{t('auth.or')}</div>
					<a class="btn btn-block gh" href={auth.githubUrl(next)}>{t('auth.github')}</a>
				{/if}
			{/if}

			<p class="switch">
				{t('auth.newHere')}
				<a href={`/signup${next === '/overview' ? '' : `?next=${encodeURIComponent(next)}`}`}
					>{t('auth.createAccount')}</a
				>
			</p>
		{/if}
	</div>
</AuthShell>

<style>
	.gh {
		text-decoration: none;
	}
	.deleted {
		margin-bottom: 20px;
		padding: 10px 14px;
		font-size: var(--text-sm);
		border-left: 3px solid var(--accent);
		border-radius: var(--radius);
		background: var(--accent-tint);
	}
</style>
