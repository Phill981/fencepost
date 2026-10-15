<script lang="ts">
	import { page } from '$app/state';
	import { errorText, hasControlPlane } from '$lib/api/request';
	import { loginHref, teamApi, type InvitePreview } from '$lib/api/team';

	const token = $derived(page.params.token ?? '');
	const here = $derived(`/invite/${token}`);

	type View =
		| { state: 'loading' }
		| { state: 'demo' }
		| { state: 'error'; message: string }
		| { state: 'ready'; invite: InvitePreview; signedInAs: string | null }
		| { state: 'joined'; orgName: string; role: string };

	let view: View = $state({ state: 'loading' });
	let busy = $state(false);
	let acceptError = $state('');

	$effect(() => {
		const t = token;
		if (!hasControlPlane()) {
			view = { state: 'demo' };
			return;
		}
		Promise.all([teamApi.invitePreview(t), teamApi.signedInEmail()])
			.then(([invite, signedInAs]) => (view = { state: 'ready', invite, signedInAs }))
			.catch(
				(e) =>
					(view = { state: 'error', message: errorText(e, 'This invite could not be loaded.') })
			);
	});

	async function accept() {
		busy = true;
		acceptError = '';
		try {
			const joined = await teamApi.acceptInvite(token);
			view = { state: 'joined', orgName: joined.orgName, role: joined.role };
		} catch (e) {
			acceptError = errorText(e, 'The invite could not be accepted.');
		} finally {
			busy = false;
		}
	}

	const sameEmail = (a: string | null, b: string) => !!a && a.toLowerCase() === b.toLowerCase();
</script>

<svelte:head>
	<title>Join an organization — Fencepost</title>
	<meta name="robots" content="noindex" />
</svelte:head>

<main class="wrap">
	<div class="card panel">
		<p class="kicker mono">fencepost · invite</p>
		{#if view.state === 'loading'}
			<p class="muted">Loading the invite…</p>
		{:else if view.state === 'demo'}
			<h1>Invites need a control plane</h1>
			<p class="muted">
				This dashboard runs in demo mode (no <span class="mono">PUBLIC_CONTROL_URL</span>), so there
				is no invite to accept.
			</p>
		{:else if view.state === 'error'}
			<h1>Invite not available</h1>
			<p class="muted">{view.message}</p>
		{:else if view.state === 'joined'}
			<h1>You joined {view.orgName}</h1>
			<p class="muted">Your role is <span class="mono">{view.role}</span>.</p>
			<a class="btn btn-primary" href="/overview">Open the dashboard</a>
		{:else}
			{@const inv = view.invite}
			<h1>Join {inv.orgName}</h1>
			<p>
				<span class="mono">{inv.invitedBy}</span> invited
				<span class="mono">{inv.email}</span> as <span class="mono">{inv.role}</span>.
			</p>
			{#if inv.status !== 'pending'}
				<p class="error">
					This invite was {inv.status}.{inv.status === 'accepted'
						? ''
						: ' Ask an admin of the organization to send a new one.'}
				</p>
				{#if inv.status === 'accepted'}<a class="btn" href="/overview">Open the dashboard</a>{/if}
			{:else if view.signedInAs === null}
				<p class="muted">Sign in with {inv.email} to accept.</p>
				<a class="btn btn-primary" href={loginHref(here)}>Sign in to accept</a>
			{:else if !sameEmail(view.signedInAs, inv.email)}
				<p class="error">
					You are signed in as <span class="mono">{view.signedInAs}</span>, but this invite is for
					<span class="mono">{inv.email}</span>. Sign in with the invited address to accept it.
				</p>
				<a class="btn" href={loginHref(here)}>Sign in with another address</a>
			{:else}
				<p class="muted">
					Expires {new Date(inv.expiresAt).toLocaleDateString('en-GB', {
						day: 'numeric',
						month: 'short',
						year: 'numeric'
					})}.
				</p>
				<button class="btn btn-primary" disabled={busy} onclick={accept}>Accept invite</button>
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
		padding: 24px;
		display: flex;
		flex-direction: column;
		gap: 12px;
		align-items: flex-start;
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
