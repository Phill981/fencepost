<script lang="ts">
	import { onMount } from 'svelte';
	import { goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';

	type Failure = 'expired' | 'used' | 'invalid' | 'unreachable';

	// Read once: the token is removed from the address bar before anything else runs.
	const token = page.url.searchParams.get('token') ?? '';

	let failure: Failure | null = $state(null);
	let message = $state('');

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
		if (token) replaceState('/login/verify', {});
		redeem();
	});
</script>

<svelte:head>
	<title>Signing in · Fencepost</title>
</svelte:head>

<div class="panel auth-card" role={failure ? 'alert' : 'status'}>
	{#if failure}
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
