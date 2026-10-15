<script lang="ts">
	import { highlight, type Lang } from '$lib/utils/highlight';

	type Fw = 'nextjs' | 'fastapi' | 'worker';
	let fw: Fw = $state('nextjs');
	let copied = $state('');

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

	async function copy(text: string, what: string) {
		try {
			await navigator.clipboard.writeText(text);
			copied = what;
			setTimeout(() => (copied = ''), 2000);
		} catch {
			copied = '';
		}
	}
</script>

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

<style>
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
</style>
