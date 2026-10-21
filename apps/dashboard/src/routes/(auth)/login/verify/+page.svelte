<script lang="ts">
	import { onMount } from 'svelte';
	import { afterNavigate, goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';
	import { forgetLinkRequest, requestedHere } from '$lib/auth/requested-link';
	import AuthShell from '$lib/components/auth/AuthShell.svelte';
	import { t } from '$lib/i18n';

	type Failure = 'expired' | 'used' | 'invalid' | 'unreachable';

	// Read once: the token is removed from the address bar before anything else runs.
	const token = page.url.searchParams.get('token') ?? '';

	let failure: Failure | null = $state(null);
	let message = $state('');
	// A link this browser did not ask for: whose account it opens, until confirmed.
	let confirmFor: { email: string; signup: boolean } | null = $state(null);
	// Two-factor step: set when the account has TOTP on (from /auth/verify, or
	// ?mfa=1 when the control plane redirected here after GitHub / a GET link).
	let mfaNext: string | null = $state(
		page.url.searchParams.get('mfa') === '1' ? safeNext(page.url.searchParams.get('next')) : null
	);
	let code = $state('');
	let mfaError = $state('');
	let mfaBusy = $state(false);

	async function submitCode(e: SubmitEvent) {
		e.preventDefault();
		mfaBusy = true;
		mfaError = '';
		try {
			const res = await auth.verifyMfa(code.trim());
			await goto(safeNext(res.next), { replaceState: true });
		} catch (err) {
			mfaError =
				err instanceof ApiError && err.status === 401
					? t('auth.expiredSession')
					: err instanceof ApiError && err.status === 429
						? t('auth.tooMany')
						: t('auth.badCode');
		} finally {
			mfaBusy = false;
		}
	}

	const COPY: Record<Failure, { readonly title: string; readonly body: string }> = {
		expired: {
			get title() {
				return t('auth.expiredTitle');
			},
			get body() {
				return t('auth.expiredBody');
			}
		},
		used: {
			get title() {
				return t('auth.usedTitle');
			},
			get body() {
				return t('auth.usedBody');
			}
		},
		invalid: {
			get title() {
				return t('auth.invalidTitle');
			},
			get body() {
				return t('auth.invalidBody');
			}
		},
		unreachable: {
			get title() {
				return t('auth.unreachableTitle');
			},
			get body() {
				return t('auth.unreachableBody');
			}
		}
	};

	function showFailure(err: unknown) {
		if (err instanceof ApiError && err.status === 0) failure = 'unreachable';
		else if (err instanceof ApiError && (err.code === 'expired' || err.code === 'used'))
			failure = err.code;
		else failure = 'invalid';
		message = err instanceof ApiError ? err.message : '';
	}

	async function open() {
		failure = null;
		if (!token || !hasControlPlane()) {
			failure = 'invalid';
			return;
		}
		try {
			const preview = await auth.previewLink(token);
			if (requestedHere(preview.email)) await redeem();
			else confirmFor = preview;
		} catch (err) {
			showFailure(err);
		}
	}

	async function redeem() {
		failure = null;
		confirmFor = null;
		try {
			const res = await auth.verify(token);
			forgetLinkRequest();
			if (res.mfa_required) {
				mfaNext = safeNext(res.next);
				return;
			}
			await goto(safeNext(res.next), { replaceState: true });
		} catch (err) {
			showFailure(err);
		}
	}

	onMount(() => {
		if (mfaNext === null) open();
	});
	// Not in onMount: on a full page load (the link from the email) the router
	// is not ready there yet and replaceState throws, so the link was never redeemed.
	afterNavigate(() => {
		if (page.url.searchParams.has('token')) replaceState('/login/verify', {});
	});
</script>

<svelte:head>
	<title>{t('auth.signingInTitle')}</title>
</svelte:head>

<AuthShell variant="signin">
	<div class="panel form-card" role={failure ? 'alert' : 'status'}>
		{#if mfaNext !== null && !failure}
			<h1>{t('auth.twoFactor')}</h1>
			<p class="lede">{t('auth.twoFactorLede')}</p>
			<form onsubmit={submitCode}>
				<label class="field">
					<span>{t('auth.code')}</span>
					<input
						class="input mono"
						bind:value={code}
						autocomplete="one-time-code"
						inputmode="text"
						required
						minlength="6"
						maxlength="32"
					/>
				</label>
				{#if mfaError}<p class="muted" role="alert">{mfaError}</p>{/if}
				<div class="actions">
					<button type="submit" class="btn btn-primary" disabled={mfaBusy}>
						{mfaBusy ? t('auth.checking') : t('auth.signIn')}
					</button>
					<a class="btn" href="/login">{t('auth.startOver')}</a>
				</div>
			</form>
		{:else if failure}
			<h1>{COPY[failure].title}</h1>
			<p class="lede">{COPY[failure].body}</p>
			{#if message && failure === 'invalid'}<p class="muted">{message}</p>{/if}
			<div class="actions">
				{#if failure === 'unreachable'}
					<button type="button" class="btn btn-primary" onclick={open}>{t('auth.tryAgain')}</button>
				{:else}
					<a class="btn btn-primary" href="/login">{t('auth.newLink')}</a>
				{/if}
				{#if failure === 'used'}
					<a class="btn" href="/overview">{t('auth.openDash')}</a>
				{/if}
			</div>
		{:else if confirmFor}
			<h1>{confirmFor.signup ? t('auth.confirmSignupTitle') : t('auth.confirmLinkTitle')}</h1>
			<p class="lede">
				{t(confirmFor.signup ? 'auth.confirmSignupBody' : 'auth.confirmLinkBody', {
					email: confirmFor.email
				})}
			</p>
			<p class="muted">{t('auth.confirmLinkHint')}</p>
			<div class="actions">
				<button type="button" class="btn btn-primary" onclick={redeem}>
					{t('auth.confirmLinkContinue', { email: confirmFor.email })}
				</button>
				<a class="btn" href="/login">{t('auth.confirmLinkCancel')}</a>
			</div>
		{:else}
			<h1>{t('auth.signingIn')}</h1>
			<p class="lede">
				<span class="spinner" aria-hidden="true"></span>
				{t('auth.checkingLink')}
			</p>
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
	.lede {
		display: flex;
		align-items: center;
		gap: 10px;
	}
</style>
