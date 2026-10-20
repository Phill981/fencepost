<script lang="ts">
	import { onDestroy } from 'svelte';
	import type { AuthConfig } from '$lib/api/auth';
	import { t } from '$lib/i18n';
	import { secondsLeft } from '$lib/signup/cooldown';

	/* After a link was sent: where it went, resend with a cooldown, "wrong
	   email? change it", and — only in dev/test without real delivery — the
	   dev-only button with the link itself. */
	let {
		email,
		devLink,
		config,
		purpose = 'signin',
		onresend,
		onreset
	}: {
		email: string;
		devLink: string | null;
		config: AuthConfig | null;
		purpose?: 'signin' | 'signup';
		onresend: () => Promise<void> | void;
		onreset: () => void;
	} = $props();

	// The control plane only sends dev_link in dev/test without a Resend key;
	// both must agree here.
	const showDev = $derived(Boolean(devLink && config?.dev_links));
	// Same landing page on this origin, whatever FENCEPOST_DASHBOARD_URL says.
	const localHref = $derived.by(() => {
		try {
			return '/login/verify' + new URL(devLink ?? '').search;
		} catch {
			return null;
		}
	});

	let sentAt = $state(Date.now());
	let now = $state(Date.now());
	let resending = $state(false);
	let resent = $state(false);
	const timer = setInterval(() => (now = Date.now()), 1000);
	onDestroy(() => clearInterval(timer));
	const wait = $derived(secondsLeft(sentAt, now));

	async function resend() {
		resending = true;
		try {
			await onresend();
			sentAt = Date.now();
			now = sentAt;
			resent = true;
		} finally {
			resending = false;
		}
	}
</script>

<div class="inbox" role="status">
	<div class="icon" aria-hidden="true">
		<svg viewBox="0 0 24 24" width="22" height="22"
			><path
				d="M3 7l9 6 9-6M4 5h16a1 1 0 011 1v12a1 1 0 01-1 1H4a1 1 0 01-1-1V6a1 1 0 011-1z"
				fill="none"
				stroke="currentColor"
				stroke-width="1.6"
				stroke-linejoin="round"
			/></svg
		>
	</div>
	<h1>{t('reg.inboxTitle')}</h1>
	<p class="lede">
		{t('reg.inboxBody1')} <strong class="mono">{email}</strong>{t('reg.inboxBody2')}
		{purpose === 'signup' ? t('reg.inboxNext') : t('reg.inboxSignIn')}
	</p>

	<div class="actions">
		<button
			type="button"
			class="btn"
			onclick={resend}
			disabled={resending || wait > 0}
			aria-describedby="resend-note"
		>
			{wait > 0 ? t('reg.resendIn', { seconds: wait }) : t('reg.resend')}
		</button>
		<span class="change"
			>{t('reg.wrongEmail')}
			<button type="button" class="link-btn" onclick={onreset}>{t('reg.changeIt')}</button></span
		>
	</div>
	<p class="inbox-note" id="resend-note" aria-live="polite">
		{resent ? t('reg.resent') : t('reg.spamHint')}
	</p>

	{#if showDev && localHref}
		<div class="dev monitor">
			<div class="dev-label">{t('auth.devOnly', { env: config?.environment ?? '' })}</div>
			<p>{t('auth.devNote')}</p>
			<a class="btn btn-primary" href={localHref} data-testid="dev-link">{t('auth.openLink')}</a>
		</div>
	{/if}
</div>

<style>
	.icon {
		display: inline-grid;
		place-items: center;
		width: 44px;
		height: 44px;
		margin-bottom: 16px;
		border-radius: 50%;
		color: var(--accent-text);
		background: var(--accent-soft);
	}
	h1 {
		font-size: var(--text-2xl);
		letter-spacing: -0.02em;
		margin-bottom: 8px;
	}
	.lede strong {
		font-weight: 500;
		color: var(--ink);
		word-break: break-all;
	}
	.actions {
		display: flex;
		align-items: center;
		gap: 16px;
		flex-wrap: wrap;
	}
	.change {
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.link-btn {
		font: inherit;
		color: var(--accent-text);
		background: none;
		border: none;
		padding: 0;
		text-decoration: underline;
		cursor: pointer;
	}
	.inbox-note {
		margin-top: 12px;
		font-size: var(--text-xs);
		color: var(--ink-2);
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
		font-weight: 600;
		color: var(--warn-text);
	}
	.dev .btn {
		text-decoration: none;
	}
</style>
