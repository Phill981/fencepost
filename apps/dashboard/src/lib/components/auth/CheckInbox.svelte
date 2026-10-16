<script lang="ts">
	import type { AuthConfig } from '$lib/api/auth';
	import { t } from '$lib/i18n';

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
	<h1>{t('auth.checkInbox')}</h1>
	<p class="lede">
		{t('auth.sentTo1')} <span class="mono">{email}</span>{t('auth.sentTo2')}
	</p>
	<div class="actions">
		<button type="button" class="btn" onclick={onresend}>{t('auth.sendAgain')}</button>
		<button type="button" class="btn" onclick={onreset}>{t('auth.differentEmail')}</button>
	</div>

	{#if showDev && localHref}
		<div class="dev monitor">
			<div class="dev-label mono">{t('auth.devOnly', { env: config?.environment ?? '' })}</div>
			<p>{t('auth.devNote')}</p>
			<a class="btn btn-primary" href={localHref} data-testid="dev-link">{t('auth.openLink')}</a>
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
