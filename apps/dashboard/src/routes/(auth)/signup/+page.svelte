<script lang="ts">
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane, type AuthConfig } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';
	import CheckInbox from '$lib/components/auth/CheckInbox.svelte';
	import { tiers } from '$lib/marketing/pricing';
	import { isPaid, parsePlan } from '$lib/onboarding/plan';
	import { t } from '$lib/i18n';

	// A new account starts in the onboarding wizard unless it was sent elsewhere.
	const next = $derived(
		page.url.searchParams.get('next') ? safeNext(page.url.searchParams.get('next')) : '/onboarding'
	);
	// The plan picked on the pricing page (`?plan=`). It travels in the sign-in
	// link, not in this browser: the control plane stores it on the new org.
	const plan = $derived(parsePlan(page.url.searchParams.get('plan')));
	const planTier = $derived(isPaid(plan) ? tiers().find((x) => x.id === plan) : undefined);

	let config: AuthConfig | null = $state(null);
	let email = $state('');
	let name = $state('');
	let orgName = $state('');
	let accept = $state(false);
	let busy = $state(false);
	let error = $state('');
	let sent: { email: string; devLink: string | null } | null = $state(null);

	const ready = $derived(Boolean(email.trim() && name.trim() && orgName.trim() && accept));

	$effect(() => {
		if (!hasControlPlane()) return;
		auth
			.config()
			.then((c) => (config = c))
			.catch(() => (config = null));
	});

	async function submit(e?: SubmitEvent) {
		e?.preventDefault();
		error = '';
		busy = true;
		try {
			const res = await auth.signup({
				email: email.trim(),
				name: name.trim(),
				org_name: orgName.trim(),
				accept_terms: accept,
				next,
				...(plan ? { plan } : {})
			});
			sent = { email: email.trim(), devLink: res.dev_link ?? null };
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>{t('auth.signupTitle')}</title>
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
		<h1>{t('auth.createYours')}</h1>
		<p class="lede">{t('auth.trial')}</p>
		{#if planTier && planTier.id !== 'growth'}
			<p class="note plan-note" data-testid="plan-note">
				{t('auth.planHint', {
					plan: planTier.name,
					price: planTier.price,
					period: planTier.period
				})}
			</p>
		{/if}

		{#if !hasControlPlane()}
			<p class="note">
				{t('auth.noControl1')}<span class="mono">PUBLIC_CONTROL_URL</span>{t(
					'auth.noControlSignup2'
				)}
				<a href="/overview">{t('auth.openDemo')}</a>.
			</p>
		{:else}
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
				<label class="field">
					{t('auth.yourName')}
					<input
						class="input"
						name="name"
						autocomplete="name"
						required
						maxlength="200"
						bind:value={name}
					/>
				</label>
				<label class="field">
					{t('auth.organisation')}
					<input
						class="input"
						name="org"
						autocomplete="organization"
						required
						maxlength="200"
						bind:value={orgName}
						placeholder="Acme GmbH"
					/>
				</label>
				<label class="terms">
					<input type="checkbox" name="accept_terms" bind:checked={accept} required />
					<span>
						{t('auth.agree1')}
						<a href="/legal/terms" target="_blank" rel="noopener"
							>{t('auth.terms')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
						>
						{t('auth.agree2')}
						<a href="/legal/privacy" target="_blank" rel="noopener"
							>{t('auth.privacy')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
						>{t('auth.agree3')}
					</span>
				</label>
				{#if error}<p class="error" role="alert">{error}</p>{/if}
				<button class="btn btn-primary btn-block" type="submit" disabled={busy || !ready}>
					{busy ? t('auth.sending') : t('auth.sendConfirm')}
				</button>
			</form>
		{/if}

		<p class="switch">
			{t('auth.haveAccount')}
			<a
				href={isPaid(plan)
					? `/login?next=${encodeURIComponent(`/billing?checkout=${plan}`)}`
					: `/login${next === '/onboarding' ? '' : `?next=${encodeURIComponent(next)}`}`}
				>{t('auth.signIn')}</a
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
	.plan-note {
		margin: -8px 0 16px;
	}
	.terms {
		display: flex;
		gap: 8px;
		align-items: flex-start;
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 4px 0 16px;
	}
	.terms input {
		margin-top: 3px;
	}
</style>
