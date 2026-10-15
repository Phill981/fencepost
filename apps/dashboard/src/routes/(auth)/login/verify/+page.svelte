<script lang="ts">
	import { onMount } from 'svelte';
	import { afterNavigate, goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';

	type Failure = 'expired' | 'used' | 'invalid' | 'unreachable';

	// Read once: the token is removed from the address bar before anything else runs.
	const token = page.url.searchParams.get('token') ?? '';

	let failure: Failure | null = $state(null);
	let message = $state('');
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
					? 'This sign-in has expired. Request a new link.'
					: err instanceof ApiError && err.status === 429
						? 'Too many attempts. Wait a few minutes and try again.'
						: 'That code did not work. Check your authenticator app and try again.';
		} finally {
			mfaBusy = false;
		}
	}

	const COPY: Record<Failure, { title: string; body: string }> = {
		expired: {
			title: 'This link has expired',
			body: 'Sign-in links work for 15 minutes. Request a new one and use it right away.'
		},
		used: {
			title: 'This link was already used',
			body: 'Each sign-in link works once. If you opened it before, you may already be signed in.'
		},
		invalid: {
			title: 'This link is not valid',
			body: 'It may be incomplete: copy the whole link from the email, or request a new one.'
		},
		unreachable: {
			title: 'Could not reach Fencepost',
			body: 'Check your connection, then try the link again.'
		}
	};

	async function redeem() {
		failure = null;
		if (!token || !hasControlPlane()) {
			failure = 'invalid';
			return;
		}
		try {
			const res = await auth.verify(token);
			if (res.mfa_required) {
				mfaNext = safeNext(res.next);
				return;
			}
			await goto(safeNext(res.next), { replaceState: true });
		} catch (err) {
			if (err instanceof ApiError && err.status === 0) failure = 'unreachable';
			else if (err instanceof ApiError && (err.code === 'expired' || err.code === 'used'))
				failure = err.code;
			else failure = 'invalid';
			message = err instanceof ApiError ? err.message : '';
		}
	}

	onMount(() => {
		if (mfaNext === null) redeem();
	});
	// Not in onMount: on a full page load (the link from the email) the router
	// is not ready there yet and replaceState throws, so the link was never redeemed.
	afterNavigate(() => {
		if (page.url.searchParams.has('token')) replaceState('/login/verify', {});
	});
</script>

<svelte:head>
	<title>Signing in · Fencepost</title>
</svelte:head>

<div class="panel auth-card" role={failure ? 'alert' : 'status'}>
	{#if mfaNext !== null && !failure}
		<h1>Two-factor authentication</h1>
		<p class="lede">Enter the 6-digit code from your authenticator app, or a recovery code.</p>
		<form onsubmit={submitCode}>
			<label class="field">
				<span>Code</span>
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
					{mfaBusy ? 'Checking…' : 'Sign in'}
				</button>
				<a class="btn" href="/login">Start over</a>
			</div>
		</form>
	{:else if failure}
		<h1>{COPY[failure].title}</h1>
		<p class="lede">{COPY[failure].body}</p>
		{#if message && failure === 'invalid'}<p class="muted">{message}</p>{/if}
		<div class="actions">
			{#if failure === 'unreachable'}
				<button type="button" class="btn btn-primary" onclick={redeem}>Try again</button>
			{:else}
				<a class="btn btn-primary" href="/login">Send a new link</a>
			{/if}
			{#if failure === 'used'}
				<a class="btn" href="/overview">Open dashboard</a>
			{/if}
		</div>
	{:else}
		<h1>Signing you in…</h1>
		<p class="lede">Checking your link.</p>
	{/if}
</div>

<style>
	.actions {
		display: flex;
		gap: 8px;
		margin-top: 8px;
	}
	.actions a {
		text-decoration: none;
	}
</style>
