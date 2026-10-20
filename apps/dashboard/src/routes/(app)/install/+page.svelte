<script lang="ts">
	import { api } from '$lib/api';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import SdkHeartbeat from '$lib/components/install/SdkHeartbeat.svelte';
	import SdkSnippets from '$lib/components/install/SdkSnippets.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { SdkStatus } from '$lib/types';
	import { t } from '$lib/i18n';

	let status: SdkStatus | null = $state(null);
	$effect(() => {
		api.sdkStatus().then((s) => (status = s));
	});

	let revealed = $state(false);
	let rotating = $state(false);
	let copied = $state('');

	function masked(key: string): string {
		return key.slice(0, 8) + '…' + key.slice(-4);
	}

	async function copy(text: string, what: string) {
		try {
			await navigator.clipboard.writeText(text);
			copied = what;
			setTimeout(() => (copied = ''), 2000);
		} catch {
			copied = '';
		}
	}

	async function rotate() {
		const { siteKey } = await api.rotateSiteKey();
		if (status) status = { ...status, siteKey };
		rotating = false;
		revealed = true;
	}
</script>

<PageHeader title={t('install.title')} showRange={false}>
	{#snippet action()}
		<a href="https://docs.fencepost.dev" class="btn" style="text-decoration: none;"
			>{t('install.sdkDocs')}</a
		>
	{/snippet}
</PageHeader>

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	<section class="col-span-8 panel section">
		<h2>{t('install.addSdk')}</h2>
		<SdkSnippets />
		<p class="muted" style="margin-top: 8px;">
			{t('install.explain1')}
			<a href="/policies">{t('install.policies')}</a>{t('install.explain2')}
		</p>
	</section>

	<section class="col-span-4 panel section">
		<h2>{t('install.siteKey')}</h2>
		{#if status}
			<p class="mono key">{revealed ? status.siteKey : masked(status.siteKey)}</p>
			<div class="key-actions">
				<button class="btn" aria-pressed={revealed} onclick={() => (revealed = !revealed)}
					>{revealed ? t('install.mask') : t('install.reveal')}</button
				>
				<button
					class="btn"
					aria-label={t('install.copyKey')}
					onclick={() => copy(status!.siteKey, 'key')}
					>{copied === 'key' ? t('common.copied') : t('common.copy')}</button
				>
				<button class="btn btn-danger" onclick={() => (rotating = true)}
					>{t('install.rotate')}</button
				>
				<span class="sr-only" role="status"
					>{copied === 'key' ? t('install.copiedAnnounce') : ''}</span
				>
			</div>
			{#if rotating}
				<div style="margin-top: 12px;">
					<ConfirmLine
						summary={t('install.rotateSummary')}
						confirmLabel={t('install.rotateKey')}
						danger
						onconfirm={rotate}
						oncancel={() => (rotating = false)}
					/>
				</div>
			{/if}

			<h2 style="margin-top: 24px;">{t('install.sdkStatus')}</h2>
			<dl class="status">
				<dt>{t('install.heartbeat')}</dt>
				<dd>
					<SdkHeartbeat heartbeat={status.heartbeat} lastSeen={status.lastSeen} />
					{#if status.heartbeat !== 'ok'}
						<p class="hb-hint">
							{t(status.heartbeat === 'stale' ? 'install.hbStaleHint' : 'install.hbNeverHint')}
						</p>
						{#if status.heartbeat === 'stale'}
							<p class="hb-hint">{t('install.hbStaleIdle')}</p>
						{/if}
					{/if}
				</dd>
				<dt>{t('install.sdkVersion')}</dt>
				<dd>{status.sdkVersion ?? '—'}</dd>
				<dt>{t('install.fastPath')}</dt>
				<dd>v{status.fastPathVersion ?? '—'}</dd>
			</dl>
		{:else}
			<p class="muted" role="status">{t('common.loading')}</p>
		{/if}
	</section>
</div>

<style>
	.section h2 {
		margin-bottom: 12px;
	}
	.key {
		font-size: var(--text-sm);
		padding: 10px 12px;
		background: var(--bg-panel);
		border-radius: var(--radius);
		word-break: break-all;
	}
	.key-actions {
		display: flex;
		gap: 8px;
		margin-top: 8px;
	}
	.status {
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 8px 16px;
		font-size: var(--text-sm);
	}
	.status dt {
		color: var(--ink-2);
	}
	.status dd {
		margin: 0;
		font-family: var(--font-mono);
		font-size: var(--text-sm);
	}
	.hb-hint {
		margin: 4px 0 0;
		font-family: var(--font-sans);
		color: var(--ink-2);
	}
</style>
