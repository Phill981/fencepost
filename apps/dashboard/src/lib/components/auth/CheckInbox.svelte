<script lang="ts">
	import type { AuthConfig } from '$lib/api/auth';

	let {
		email,
		devLink,
		config,
		onresend,
		onreset
	}: {
		email: string;
		devLink: string | null;
		config: AuthConfig | null;
		onresend: () => void;
		onreset: () => void;
	} = $props();

	// The control plane only sends dev_link in dev/test; both must agree here.
	const showDev = $derived(Boolean(devLink && config?.dev_links));
	// Same landing page on this origin, whatever FENCEPOST_DASHBOARD_URL says.
	const localHref = $derived.by(() => {
		try {
			return '/login/verify' + new URL(devLink ?? '').search;
		} catch {
			return null;
		}
	});
</script>

<div class="panel auth-card" role="status">
	<h1>Check your inbox</h1>
	<p class="lede">
		We sent a sign-in link to <span class="mono">{email}</span>. It works once and expires in 15
		minutes.
	</p>
	<div class="actions">
		<button type="button" class="btn" onclick={onresend}>Send again</button>
		<button type="button" class="btn" onclick={onreset}>Use a different email</button>
	</div>

	{#if showDev && localHref}
		<div class="dev monitor">
			<div class="dev-label mono">dev only · {config?.environment}</div>
			<p>
				This environment never sends email (the link is only logged by the control plane). Open it
				directly:
			</p>
			<a class="btn btn-primary" href={localHref} data-testid="dev-link">Open sign-in link</a>
		</div>
	{/if}
</div>

<style>
	.actions {
		display: flex;
		gap: 8px;
	}
	.dev {
		margin-top: 20px;
		padding: 12px;
		border: 1px dashed var(--warn);
		border-radius: var(--radius);
		font-size: var(--text-sm);
	}
	.dev p {
		color: var(--ink-2);
		margin: 4px 0 10px;
	}
	.dev-label {
		font-size: var(--text-xs);
		color: var(--warn);
		text-transform: uppercase;
		letter-spacing: 0.04em;
	}
	.dev .btn {
		text-decoration: none;
	}
</style>
