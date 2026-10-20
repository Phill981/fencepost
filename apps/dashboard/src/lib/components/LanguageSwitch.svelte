<script lang="ts">
	import { chooseLocale } from '$lib/auth/locale';
	import { i18n, LOCALE_NAME, LOCALES, t, type Locale } from '$lib/i18n';

	let { compact = false, onchange }: { compact?: boolean; onchange?: (l: Locale) => void } =
		$props();

	function choose(l: Locale) {
		void chooseLocale(l);
		onchange?.(l);
	}
</script>

<div class="seg lang" role="group" aria-label={t('lang.label')}>
	{#each LOCALES as l (l)}
		<button
			type="button"
			class="seg-btn"
			lang={l}
			aria-pressed={i18n.locale === l}
			title={LOCALE_NAME[l]}
			onclick={() => choose(l)}
			>{#if compact}{l.toUpperCase()}<span class="sr-only">
					– {LOCALE_NAME[l]}</span
				>{:else}{LOCALE_NAME[l]}{/if}</button
		>
	{/each}
</div>

<style>
	.lang {
		flex: none;
	}
</style>
