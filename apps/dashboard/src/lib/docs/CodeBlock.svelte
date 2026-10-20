<script lang="ts">
	import { highlight } from '$lib/utils/highlight';
	import type { CodeLang } from './types';
	import { t } from '$lib/i18n';

	let { code, lang, title }: { code: string; lang: CodeLang; title?: string } = $props();

	// The highlighter knows two grammars; JSON, Go and PHP read fine as TS
	// (`//` comments, quoted strings), and shell/TOML/Ruby share Python's `#`
	// comments and quoting. Plain text stays unhighlighted.
	const grammar = $derived(
		lang === 'ts' || lang === 'json' || lang === 'go' || lang === 'php'
			? 'ts'
			: lang === 'python' || lang === 'sh' || lang === 'toml' || lang === 'ruby'
				? 'python'
				: null
	);
	const html = $derived(grammar ? highlight(code, grammar) : null);

	let copied = $state(false);
	let timer: ReturnType<typeof setTimeout> | undefined;

	async function copy() {
		try {
			await navigator.clipboard.writeText(code);
			copied = true;
			clearTimeout(timer);
			timer = setTimeout(() => (copied = false), 1500);
		} catch {
			// Clipboard unavailable (insecure context, denied permission): leave the text selectable.
		}
	}
</script>

<figure class="code panel">
	<figcaption>
		<span class="label" class:mono={Boolean(title)}>{title ?? lang}</span>
		<button type="button" class="btn btn-sm copy" onclick={copy}>
			{copied ? t('docs.copied') : t('docs.copy')}<span class="sr-only">
				({t('docs.copyCode')})</span
			>
		</button>
	</figcaption>
	{#if html}
		<!-- eslint-disable-next-line svelte/no-at-html-tags -- static docs snippet, highlighter escapes all input -->
		<pre tabindex="0">{@html html}</pre>
	{:else}
		<pre tabindex="0">{code}</pre>
	{/if}
</figure>

<style>
	.code {
		margin: 16px 0 20px;
		overflow: hidden;
		border-radius: var(--radius);
		border-color: transparent;
		box-shadow: none;
		background: var(--bg-panel);
	}
	figcaption {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		padding: 6px 8px 6px 16px;
		border-bottom: 1px solid var(--border);
	}
	.label {
		font-size: var(--text-xs);
		font-weight: 500;
		color: var(--ink-2);
	}
	.label.mono {
		font-weight: 400;
	}
	.copy {
		height: 26px;
		padding: 0 10px;
		font-size: var(--text-xs);
		background: var(--surface);
	}
	pre {
		margin: 0;
		padding: 14px 16px;
		overflow-x: auto;
		font-size: var(--text-sm);
		line-height: 1.7;
		white-space: pre;
	}
	pre :global(.tok-comment) {
		color: var(--ink-2);
		font-style: italic;
	}
	pre :global(.tok-string) {
		color: var(--accent);
	}
	pre :global(.tok-keyword) {
		font-weight: 600;
	}
</style>
