<script lang="ts">
	import { chooseLocale } from '$lib/auth/locale';
	import { i18n, LOCALE_NAME, LOCALES, t, type Locale } from '$lib/i18n';

	// With `hrefs` (a localized marketing page) each language is a link to that
	// language's URL; the click also stores the choice. Without, buttons.
	let {
		compact = false,
		hrefs,
		onchange
	}: {
		compact?: boolean;
		hrefs?: Record<Locale, string>;
		onchange?: (l: Locale) => void;
	} = $props();

	function choose(l: Locale) {
		void chooseLocale(l);
		onchange?.(l);
	}
</script>

{#snippet label(l: Locale)}{#if compact}{l.toUpperCase()}<span class="sr-only">
			– {LOCALE_NAME[l]}</span
		>{:else}{LOCALE_NAME[l]}{/if}{/snippet}

<div class="seg lang" role="group" aria-label={t('lang.label')}>
	{#each LOCALES as l (l)}
		{#if hrefs}
			<a
				class="seg-btn"
				href={hrefs[l]}
				lang={l}
				hreflang={l}
				aria-current={i18n.locale === l ? 'true' : undefined}
				title={LOCALE_NAME[l]}
				onclick={() => choose(l)}>{@render label(l)}</a
			>
		{:else}
			<button
				type="button"
				class="seg-btn"
				lang={l}
				aria-pressed={i18n.locale === l}
				title={LOCALE_NAME[l]}
				onclick={() => choose(l)}>{@render label(l)}</button
			>
		{/if}
	{/each}
</div>

<style>
	.lang {
		flex: none;
	}
	a.seg-btn {
		display: inline-flex;
		align-items: center;
		text-decoration: none;
	}
</style>
