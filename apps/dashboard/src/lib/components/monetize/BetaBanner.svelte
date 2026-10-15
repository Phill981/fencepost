<script lang="ts">
	/**
	 * The pay-per-crawl beta banner: always shown on /monetize. Settlement is
	 * not live, so every amount on the page is what WOULD be billed.
	 */
	import { t } from '$lib/i18n';

	let { note, demo = false }: { note: string; demo?: boolean } = $props();
</script>

<aside class="banner panel" role="note" aria-label={t('ppc.bannerLabel')}>
	<span class="tag mono">{t('ppc.beta')}</span>
	<p>
		<strong>{t('ppc.notLive')}</strong>
		{note}
		{#if demo}<span class="demo mono">{t('ppc.demoData')}</span>{/if}
	</p>
</aside>

<style>
	.banner {
		display: flex;
		align-items: baseline;
		gap: 12px;
		padding: 10px var(--gutter);
		border-color: var(--warn);
		border-left: 3px solid var(--warn);
	}
	.tag {
		font-size: var(--text-xs);
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--warn);
		border: 1px solid var(--warn);
		border-radius: var(--radius);
		padding: 0 6px;
		white-space: nowrap;
	}
	p {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink);
	}
	.demo {
		margin-left: 6px;
		font-size: var(--text-xs);
		padding: 1px 6px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
</style>
