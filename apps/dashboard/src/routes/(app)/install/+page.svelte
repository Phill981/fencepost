<script lang="ts">
	import { api } from '$lib/api';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import SdkSnippets from '$lib/components/install/SdkSnippets.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { SdkStatus } from '$lib/types';
	import { timeAgo } from '$lib/utils/format';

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

<PageHeader title="Install" showRange={false}>
	{#snippet action()}
		<a href="https://docs.fencepost.dev" class="btn" style="text-decoration: none;">SDK docs</a>
	{/snippet}
</PageHeader>

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	<section class="col-span-8 panel section">
		<h2>Add the SDK</h2>
		<SdkSnippets />
		<p class="muted" style="margin-top: 8px;">
			The SDK classifies every request locally against the fast-path table and applies your
			<a href="/policies">policies</a>; verdicts stream back here.
		</p>
	</section>

	<section class="col-span-4 panel section">
		<h2>Site key</h2>
		{#if status}
			<p class="mono key">{revealed ? status.siteKey : masked(status.siteKey)}</p>
			<div class="key-actions">
				<button class="btn" onclick={() => (revealed = !revealed)}
					>{revealed ? 'Mask' : 'Reveal'}</button
				>
				<button class="btn" onclick={() => copy(status!.siteKey, 'key')}
					>{copied === 'key' ? 'Copied' : 'Copy'}</button
				>
				<button class="btn btn-danger" onclick={() => (rotating = true)}>Rotate</button>
			</div>
			{#if rotating}
				<div style="margin-top: 12px;">
					<ConfirmLine
						summary="Rotate the site key — every deployed SDK keeps working for 24 h on the old key, then must use the new one."
						confirmLabel="Rotate key"
						danger
						onconfirm={rotate}
						oncancel={() => (rotating = false)}
					/>
				</div>
			{/if}

			<h2 style="margin-top: 24px;">SDK status</h2>
			<dl class="status mono">
				<dt>heartbeat</dt>
				<dd>
					<span
						class="dot"
						style:background={status.heartbeat === 'ok' ? 'var(--accent)' : 'var(--warn)'}
					></span>
					{status.heartbeat}
					{#if status.lastSeen}· {timeAgo(status.lastSeen)}{/if}
				</dd>
				<dt>sdk version</dt>
				<dd>{status.sdkVersion ?? '—'}</dd>
				<dt>fast-path table</dt>
				<dd>v{status.fastPathVersion ?? '—'}</dd>
			</dl>
		{:else}
			<p class="muted">Loading…</p>
		{/if}
	</section>
</div>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
	.key {
		font-size: var(--text-sm);
		padding: 8px;
		background: var(--bg-inset);
		border: 1px solid var(--rule);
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
		gap: 6px 16px;
		font-size: var(--text-xs);
	}
	.status dt {
		color: var(--ink-2);
	}
	.dot {
		display: inline-block;
		width: 8px;
		height: 8px;
		border-radius: 2px;
		margin-right: 4px;
	}
</style>
