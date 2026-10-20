<script lang="ts">
	import { page } from '$app/state';
	import { siteHref } from '$lib/hosts';
	import { auth } from '$lib/api/auth';
	import { errorText, hasControlPlane } from '$lib/api/request';
	import { ROLE_LABEL, loginHref, teamApi, type InvitePreview } from '$lib/api/team';
	import { t } from '$lib/i18n';
	import { fmtDate } from '$lib/utils/format';
	import type { Role } from '$lib/types';

	const token = $derived(page.params.token ?? '');
	const here = $derived(`/invite/${token}`);

	type View =
		| { state: 'loading' }
		| { state: 'demo' }
		| { state: 'error'; message: string }
		| {
				state: 'ready';
				invite: InvitePreview;
				signedInAs: string | null;
				/** A sign-in link created this account: the terms are accepted here. */
				needsConsent: boolean;
		  }
		| { state: 'joined'; orgName: string; role: string };

	let view: View = $state({ state: 'loading' });
	let busy = $state(false);
	let acceptError = $state('');
	let acceptTerms = $state(false);

	$effect(() => {
		const tok = token;
		if (!hasControlPlane()) {
			view = { state: 'demo' };
			return;
		}
		Promise.all([teamApi.invitePreview(tok), auth.me()])
			.then(
				([invite, me]) =>
					(view = {
						state: 'ready',
						invite,
						signedInAs: me?.email || null,
						needsConsent: !!me?.consent_missing
					})
			)
			.catch((e) => (view = { state: 'error', message: errorText(e, t('invite.loadFailed')) }));
	});

	async function accept() {
		busy = true;
		acceptError = '';
		try {
			const joined = await teamApi.acceptInvite(token, acceptTerms);
			view = { state: 'joined', orgName: joined.orgName, role: joined.role };
		} catch (e) {
			acceptError = errorText(e, t('invite.acceptFailed'));
		} finally {
			busy = false;
		}
	}

	const roleName = (r: string) => ROLE_LABEL[r as Role] ?? r;

	const sameEmail = (a: string | null, b: string) => !!a && a.toLowerCase() === b.toLowerCase();
</script>

<svelte:head>
	<title>{t('invite.pageTitle')}</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<main class="wrap" id="main" tabindex="-1">
	<div class="card panel">
		<p class="kicker mono">{t('invite.kicker')}</p>
		{#if view.state === 'loading'}
			<p class="muted" role="status">{t('invite.loading')}</p>
		{:else if view.state === 'demo'}
			<h1>{t('invite.needsControl')}</h1>
			<p class="muted">
				{t('invite.demo1')} <span class="mono">PUBLIC_CONTROL_URL</span>{t('invite.demo2')}
			</p>
		{:else if view.state === 'error'}
			<h1>{t('invite.notAvailable')}</h1>
			<p class="muted">{view.message}</p>
		{:else if view.state === 'joined'}
			<h1>{t('invite.joined', { org: view.orgName })}</h1>
			<p class="muted" role="status">
				{t('invite.yourRole')} <span class="mono">{roleName(view.role)}</span>.
			</p>
			<a class="btn btn-primary" href="/overview">{t('invite.openDashboard')}</a>
		{:else}
			{@const inv = view.invite}
			<h1>{t('invite.join', { org: inv.orgName })}</h1>
			<p>
				<span class="mono">{inv.invitedBy}</span>
				{t('invite.invited')}
				<span class="mono">{inv.email}</span>
				{t('invite.as')} <span class="mono">{roleName(inv.role)}</span>.
			</p>
			{#if inv.status !== 'pending'}
				<p class="error">
					{t('invite.wasStatus', { status: t(`invite.status.${inv.status}`) })}{inv.status ===
					'accepted'
						? ''
						: t('invite.askAdmin')}
				</p>
				{#if inv.status === 'accepted'}<a class="btn" href="/overview"
						>{t('invite.openDashboard')}</a
					>{/if}
			{:else if view.signedInAs === null}
				<p class="muted">{t('invite.signInWith', { email: inv.email })}</p>
				<a class="btn btn-primary" href={loginHref(here)}>{t('invite.signInToAccept')}</a>
			{:else if !sameEmail(view.signedInAs, inv.email)}
				<p class="error">
					{t('invite.wrong1')} <span class="mono">{view.signedInAs}</span>{t('invite.wrong2')}
					<span class="mono">{inv.email}</span>{t('invite.wrong3')}
				</p>
				<a class="btn" href={loginHref(here)}>{t('invite.otherAddress')}</a>
			{:else}
				<p class="muted">
					{t('invite.expires', { date: fmtDate(inv.expiresAt) })}
				</p>
				{#if view.needsConsent}
					<label class="check">
						<input type="checkbox" name="accept_terms" bind:checked={acceptTerms} />
						<span>
							{t('auth.agree1')}
							<a href={siteHref('/legal/terms')} target="_blank" rel="noopener"
								>{t('auth.terms')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
							>
							{t('auth.agree2')}
							<a href={siteHref('/legal/privacy')} target="_blank" rel="noopener"
								>{t('auth.privacy')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
							>{t('auth.agree3')}
						</span>
					</label>
				{/if}
				<button
					class="btn btn-primary"
					disabled={busy || (view.needsConsent && !acceptTerms)}
					onclick={accept}>{t('invite.accept')}</button
				>
			{/if}
			{#if acceptError}<p class="error" role="alert">{acceptError}</p>{/if}
		{/if}
	</div>
</main>

<style>
	.wrap {
		min-height: 100vh;
		display: flex;
		align-items: center;
		justify-content: center;
		padding: 32px;
		background: var(--bg);
	}
	.card {
		width: 460px;
		padding: 32px;
		display: flex;
		flex-direction: column;
		gap: 12px;
		align-items: flex-start;
	}
	.check {
		display: flex;
		gap: 10px;
		align-items: flex-start;
		font-size: var(--text-sm);
		line-height: 1.5;
		color: var(--ink-2);
	}
	.check input {
		margin-top: 3px;
	}
	.kicker {
		color: var(--ink-2);
		font-size: var(--text-xs);
	}
	.btn {
		text-decoration: none;
	}
	.error {
		color: var(--block);
		font-size: var(--text-sm);
	}
</style>
