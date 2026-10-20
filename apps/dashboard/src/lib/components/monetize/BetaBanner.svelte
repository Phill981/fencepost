<script lang="ts">
	/**
	 * The pay-per-crawl beta banner: always shown on /monetize. Settlement is
	 * not live, so every amount on the page is what WOULD be billed.
	 */
	import { t } from '$lib/i18n';

	let { note, demo = false }: { note: string; demo?: boolean } = $props();
</script>

<aside class="banner panel" role="note" aria-label={t('ppc.bannerLabel')}>
	<span class="tag tag-warn">{t('ppc.beta')}</span>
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
		border-left: 3px solid var(--warn);
	}
	p {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink);
	}
	.demo {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
	}
</style>
