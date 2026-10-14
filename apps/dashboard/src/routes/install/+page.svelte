<script lang="ts">
	import { api } from '$lib/api';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { SdkStatus } from '$lib/types';
	import { timeAgo } from '$lib/utils/format';
	import { highlight, type Lang } from '$lib/utils/highlight';

	let status: SdkStatus | null = $state(null);
	$effect(() => {
		api.sdkStatus().then((s) => (status = s));
	});

	let revealed = $state(false);
	let rotating = $state(false);
	let copied = $state('');

	type Fw = 'nextjs' | 'fastapi' | 'worker';
	let fw: Fw = $state('nextjs');

	const SNIPPETS: Record<Fw, { label: string; code: string; lang: Lang }> = {
		nextjs: {
			label: 'Next.js',
			lang: 'ts',
			code: `// middleware.ts
import { fencepost } from '@fencepost/next';

export const middleware = fencepost({
  siteKey: process.env.FENCEPOST_SITE_KEY!,
  // verdicts: human | verified_search | verified_ai_crawler
  //           | unverified_automation | unknown
});

export const config = { matcher: '/((?!_next/static).*)' };`
		},
		fastapi: {
			label: 'FastAPI / ASGI',
			lang: 'python',
			code: `# main.py
from fastapi import FastAPI
from fencepost.asgi import FencepostMiddleware

app = FastAPI()
app.add_middleware(
    FencepostMiddleware,
    site_key=os.environ["FENCEPOST_SITE_KEY"],
)`
		},
		worker: {
			label: 'Cloudflare Worker',
			lang: 'ts',
			code: `// worker.ts
import { withFencepost } from '@fencepost/worker';

export default withFencepost(
  { siteKey: env.FENCEPOST_SITE_KEY },
  {
    async fetch(request, env, ctx) {
      return fetch(request); // your origin
    },
  },
);`
		}
	};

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
		<div class="tabs" role="tablist">
			{#each Object.entries(SNIPPETS) as [id, s] (id)}
				<button
					class="tab"
					role="tab"
					aria-selected={fw === id}
					class:active={fw === id}
					onclick={() => (fw = id as Fw)}>{s.label}</button
				>
			{/each}
		</div>
		<div class="code panel">
			<!-- eslint-disable-next-line svelte/no-at-html-tags -- static snippets, highlighter escapes all input -->
			<pre>{@html highlight(SNIPPETS[fw].code, SNIPPETS[fw].lang)}</pre>
			<button class="btn copy" onclick={() => copy(SNIPPETS[fw].code, fw)}>
				{copied === fw ? 'Copied' : 'Copy'}
			</button>
		</div>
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
	.tabs {
		display: flex;
		gap: 4px;
		border-bottom: 1px solid var(--rule);
		margin-bottom: var(--gutter);
	}
	.tab {
		background: none;
		border: none;
		border-bottom: 2px solid transparent;
		padding: 6px 10px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		cursor: pointer;
	}
	.tab.active {
		color: var(--ink);
		border-bottom-color: var(--accent);
	}
	.code {
		position: relative;
		padding: 12px;
		overflow-x: auto;
	}
	.code pre {
		font-size: var(--text-sm);
		line-height: 1.5;
	}
	/* Highlighter tokens come in via {@html}, so they need :global. */
	.code pre :global(.tok-comment) {
		color: var(--ink-2);
		font-style: italic;
	}
	.code pre :global(.tok-string) {
		color: var(--accent);
	}
	.code pre :global(.tok-keyword) {
		font-weight: 600;
	}
	.copy {
		position: absolute;
		top: 8px;
		right: 8px;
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
