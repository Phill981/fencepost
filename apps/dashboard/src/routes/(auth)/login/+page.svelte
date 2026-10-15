<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane, type AuthConfig } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';
	import CheckInbox from '$lib/components/auth/CheckInbox.svelte';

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
			error = err instanceof ApiError ? err.message : 'Something went wrong. Try again.';
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>Sign in · Fencepost</title>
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
		<h1>Sign in</h1>
		<p class="lede">We'll email you a link. No password to remember.</p>

		{#if !hasControlPlane()}
			<p class="note">
				No control plane is configured (<span class="mono">PUBLIC_CONTROL_URL</span>), so the
				dashboard runs on demo data. <a href="/overview">Open the demo</a>.
			</p>
		{:else if config?.open_dashboard}
			<p class="note">
				This deployment runs in open lab mode: no sign-in needed.
				<a href={next}>Open the dashboard</a>.
			</p>
		{:else}
			{#if unreachable}
				<p class="error" role="alert">Could not reach Fencepost. Check your connection.</p>
			{/if}
			<form onsubmit={submit}>
				<label class="field">
					Work email
					<input
						class="input"
						type="email"
						name="email"
						autocomplete="email"
						required
						bind:value={email}
						placeholder="you@company.com"
					/>
				</label>
				{#if error}<p class="error" role="alert">{error}</p>{/if}
				<button class="btn btn-primary btn-block" type="submit" disabled={busy || !email.trim()}>
					{busy ? 'Sending…' : 'Email me a sign-in link'}
				</button>
			</form>

			{#if config?.github}
				<div class="divider">or</div>
				<a class="btn btn-block gh" href={auth.githubUrl(next)}>Continue with GitHub</a>
			{/if}
		{/if}

		<p class="switch">
			New to Fencepost? <a
				href={`/signup${next === '/overview' ? '' : `?next=${encodeURIComponent(next)}`}`}
				>Create an account</a
			>
		</p>
	</div>
{/if}

<style>
	.note {
		font-size: var(--text-sm);
		color: var(--ink-2);
		padding: 10px 12px;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		background: var(--bg-inset);
	}
	.gh {
		text-decoration: none;
	}
</style>
