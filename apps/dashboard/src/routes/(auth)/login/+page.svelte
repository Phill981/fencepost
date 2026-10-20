<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane, type AuthConfig } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';
	import CheckInbox from '$lib/components/auth/CheckInbox.svelte';
	import { t } from '$lib/i18n';

	const next = $derived(safeNext(page.url.searchParams.get('next')));

	let config: AuthConfig | null = $state(null);
	let unreachable = $state(false);
	let email = $state('');
	let busy = $state(false);
	let error = $state('');
	let sent: { email: string; devLink: string | null } | null = $state(null);

	$effect(() => {
		if (!hasControlPlane()) return;
		auth
			.config()
			.then(async (c) => {
				config = c;
				if (c.open_dashboard) return;
				const me = await auth.me().catch(() => null);
				if (me) goto(next, { replaceState: true });
			})
			.catch(() => (unreachable = true));
	});

	async function submit(e?: SubmitEvent) {
		e?.preventDefault();
		error = '';
		busy = true;
		try {
			const res = await auth.requestLink(email.trim(), next);
			sent = { email: email.trim(), devLink: res.dev_link ?? null };
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>{t('auth.signInTitle')}</title>
</svelte:head>

{#if sent}
	<CheckInbox
		email={sent.email}
		devLink={sent.devLink}
		{config}
		onresend={() => submit()}
		onreset={() => (sent = null)}
	/>
{:else}
	<div class="panel auth-card">
		<h1>{t('auth.signIn')}</h1>
		<p class="lede">{t('auth.signInLede')}</p>

		{#if !hasControlPlane()}
			<p class="note">
				{t('auth.noControl1')}<span class="mono">PUBLIC_CONTROL_URL</span>{t('auth.noControl2')}
				<a href="/overview">{t('auth.openDemo')}</a>.
			</p>
		{:else if config?.open_dashboard}
			<p class="note">
				{t('auth.openLab')}
				<a href={next}>{t('auth.openDashboard')}</a>.
			</p>
		{:else}
			{#if unreachable}
				<p class="error" role="alert">{t('auth.unreachable')}</p>
			{/if}
			<form onsubmit={submit}>
				<label class="field">
					{t('auth.workEmail')}
					<input
						class="input"
						type="email"
						name="email"
						autocomplete="email"
						required
						bind:value={email}
						placeholder={t('auth.emailPlaceholder')}
					/>
				</label>
				{#if error}<p class="error" role="alert">{error}</p>{/if}
				<button class="btn btn-primary btn-block" type="submit" disabled={busy || !email.trim()}>
					{busy ? t('auth.sending') : t('auth.sendLink')}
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
	</div>
{/if}

<style>
	.note {
		font-size: var(--text-sm);
		color: var(--ink-2);
		padding: 10px 12px;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--bg-inset);
	}
	.gh {
		text-decoration: none;
	}
</style>
