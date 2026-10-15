<script lang="ts">
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane, type AuthConfig } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';
	import CheckInbox from '$lib/components/auth/CheckInbox.svelte';

	// A new account starts in the onboarding wizard unless it was sent elsewhere.
	const next = $derived(
		page.url.searchParams.get('next') ? safeNext(page.url.searchParams.get('next')) : '/onboarding'
	);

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
				next
			});
			sent = { email: email.trim(), devLink: res.dev_link ?? null };
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Something went wrong. Try again.';
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head>
	<title>Create account · Fencepost</title>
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
		<h1>Create your account</h1>
		<p class="lede">14-day trial of the Growth plan. No card needed.</p>

		{#if !hasControlPlane()}
			<p class="note">
				No control plane is configured (<span class="mono">PUBLIC_CONTROL_URL</span>), so accounts
				cannot be created here. <a href="/overview">Open the demo</a>.
			</p>
		{:else}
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
				<label class="field">
					Your name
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
					Organisation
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
						I agree to the <a href="/legal/terms" target="_blank" rel="noopener">terms of service</a
						>
						and have read the
						<a href="/legal/privacy" target="_blank" rel="noopener">privacy policy</a>.
					</span>
				</label>
				{#if error}<p class="error" role="alert">{error}</p>{/if}
				<button class="btn btn-primary btn-block" type="submit" disabled={busy || !ready}>
					{busy ? 'Sending…' : 'Email me a confirmation link'}
				</button>
			</form>
		{/if}

		<p class="switch">
			Already have an account? <a
				href={`/login${next === '/onboarding' ? '' : `?next=${encodeURIComponent(next)}`}`}
				>Sign in</a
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
