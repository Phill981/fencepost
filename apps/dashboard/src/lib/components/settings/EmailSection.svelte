<script lang="ts">
	import { ApiError, auth } from '$lib/api/auth';
	import { accountApi } from '$lib/api/account';
	import { session } from '$lib/auth/session.svelte';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { emailProblem, normalizeEmail } from '$lib/signup/validate';
	import { toast } from '$lib/toast.svelte';
	import { fmtDateTime } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	/* Settings → Email address. A change is a request: the link goes to the
	   new address and only opening it switches (apps/control
	   services/email_change.py); the old address is told afterwards. */
	const me = $derived(session.me);
	const pending = $derived(me?.pending_email ?? null);

	let next = $state('');
	let touched = $state(false);
	let busy = $state(false);
	let error = $state('');
	let sentTo = $state('');
	// Re-authentication: an authenticator code (two-factor on), or a fresh
	// sign-in through a link to the current address.
	let code = $state('');
	let reauth = $state(false);
	let linkSent = $state(false);
	const mfa = $derived(Boolean(me?.mfa_enabled));

	const problem = $derived.by(() => {
		if (!touched) return null;
		const p = emailProblem(next);
		if (p === 'required') return t('reg.err.emailRequired');
		if (p === 'disposable') return t('reg.err.emailDisposable');
		if (p) return t('reg.err.emailInvalid');
		if (me && normalizeEmail(next) === me.email) return t('acct.email.errSame');
		return null;
	});

	async function refreshMe() {
		const fresh = await auth.me().catch(() => null);
		if (fresh) session.me = fresh;
	}

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		touched = true;
		if (problem || emailProblem(next)) return;
		busy = true;
		error = '';
		try {
			const out = await accountApi.requestEmailChange(next.trim(), code.trim() || undefined);
			sentTo = out.email;
			next = '';
			code = '';
			reauth = false;
			touched = false;
			toast(t('acct.email.toastSent'));
			await refreshMe();
		} catch (err) {
			if (err instanceof ApiError && err.code === 'disposable_email') {
				error = t('reg.err.emailDisposable');
			} else if (err instanceof ApiError && err.code === 'same_email') {
				error = t('acct.email.errSame');
			} else if (err instanceof ApiError && err.code === 'reauth_required') {
				reauth = true;
			} else if (err instanceof ApiError && err.code === 'reauth_mfa') {
				error = t('acct.email.errCodeNeeded');
			} else if (err instanceof ApiError && err.status === 400 && mfa) {
				error = t('auth.badCode');
			} else {
				error = err instanceof ApiError ? err.message : t('auth.genericError');
			}
		} finally {
			busy = false;
		}
	}

	async function signInAgain() {
		if (!me) return;
		busy = true;
		error = '';
		try {
			await auth.requestLink(me.email, '/settings#email');
			linkSent = true;
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	async function cancel() {
		busy = true;
		error = '';
		try {
			await accountApi.cancelEmailChange();
			sentTo = '';
			toast(t('acct.email.cancelled'));
			await refreshMe();
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

{#if me}
	<section class="col-span-12 panel section acct" id="email" aria-labelledby="settings-email">
		<header class="acct-head">
			<div class="grow">
				<h2 id="settings-email">{t('acct.email.title')}</h2>
				<p class="muted lede">{t('acct.email.lede')}</p>
			</div>
		</header>

		<dl class="current">
			<dt>{t('acct.email.current')}</dt>
			<dd>
				<span class="mono">{me.email}</span>
				{#if me.email_verified_at}<span class="badge badge-allow">{t('acct.email.verified')}</span
					>{/if}
			</dd>
		</dl>

		{#if pending}
			<div class="pending panel-inset" role="status">
				<div class="grow">
					<p>{t('acct.email.pending', { email: pending.email })}</p>
					{#if pending.expires_at}
						<p class="note">
							{t('acct.email.pendingUntil', { time: fmtDateTime(pending.expires_at) })}
						</p>
					{/if}
				</div>
				<button type="button" class="btn" disabled={busy} onclick={cancel}
					>{t('acct.email.cancel')}</button
				>
			</div>
		{:else if sentTo}
			<p class="note sent">{t('acct.email.sent', { email: sentTo })}</p>
		{/if}

		<form class="change" onsubmit={submit} novalidate>
			<FormField
				id="em-new"
				label={t('acct.email.new')}
				hint={t('acct.email.newHint')}
				error={problem}
			>
				<input
					id="em-new"
					class="input"
					type="email"
					autocomplete="email"
					maxlength="320"
					bind:value={next}
					onblur={() => (touched = next.trim() !== '')}
					aria-invalid={!!problem}
					aria-describedby={describedBy('em-new', 'hint', problem)}
				/>
			</FormField>
			{#if mfa}
				<FormField id="em-code" label={t('acct.email.code')} hint={t('acct.email.codeHint')}>
					<input
						id="em-code"
						class="input mono code"
						autocomplete="one-time-code"
						inputmode="numeric"
						maxlength="8"
						bind:value={code}
						aria-describedby={describedBy('em-code', 'hint', null)}
					/>
				</FormField>
			{/if}
			<button
				class="btn btn-primary"
				type="submit"
				disabled={busy || !next.trim() || (mfa && !code.trim())}
				>{busy ? t('common.saving') : t('acct.email.send')}</button
			>
		</form>
		{#if reauth}
			<div class="reauth panel-inset" role="alert">
				<p>{t('acct.email.reauth', { email: me.email })}</p>
				{#if linkSent}
					<p class="note">{t('acct.email.reauthSent', { email: me.email })}</p>
				{:else}
					<button type="button" class="btn" disabled={busy} onclick={signInAgain}
						>{t('acct.email.reauthSend')}</button
					>
				{/if}
			</div>
		{/if}
		{#if error}<p class="error small" role="alert">{error}</p>{/if}
	</section>
{/if}

<style>
	.current {
		display: flex;
		gap: 16px;
		align-items: baseline;
		margin: 0 0 16px;
		font-size: var(--text-sm);
	}
	.current dt {
		color: var(--ink-2);
		min-width: 120px;
	}
	.current dd {
		margin: 0;
		display: flex;
		gap: 10px;
		align-items: center;
	}
	.pending {
		display: flex;
		align-items: center;
		gap: 12px;
		margin-bottom: 16px;
		padding: 10px 12px 10px 14px;
		font-size: var(--text-sm);
		border-left: 3px solid var(--warn);
	}
	.pending p {
		margin: 0;
	}
	.sent {
		margin: 0 0 16px;
	}
	.change {
		display: flex;
		align-items: flex-start;
		gap: 12px;
		max-width: 640px;
	}
	.change :global(.form-field) {
		flex: 1;
		margin-bottom: 0;
	}
	.change .code {
		width: 120px;
	}
	.reauth {
		margin-top: 12px;
		padding: 10px 14px;
		max-width: 640px;
		font-size: var(--text-sm);
		border-left: 3px solid var(--warn);
	}
	.reauth p {
		margin: 0 0 8px;
	}
	.change .btn {
		margin-top: 26px;
		height: 40px;
	}
</style>
