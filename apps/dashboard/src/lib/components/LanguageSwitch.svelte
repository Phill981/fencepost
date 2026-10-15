<script lang="ts">
	import { i18n, LOCALE_NAME, LOCALES, setLocale, t, type Locale } from '$lib/i18n';

	let { compact = false, onchange }: { compact?: boolean; onchange?: (l: Locale) => void } =
		$props();

	function choose(l: Locale) {
		setLocale(l);
		onchange?.(l);
	}
</script>

<div class="lang" role="group" aria-label={t('lang.label')}>
	{#each LOCALES as l (l)}
		<button
			type="button"
			class="lang-btn"
			class:mono={compact}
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
		display: inline-flex;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		overflow: hidden;
		background: var(--bg-inset);
		flex: none;
	}
	.lang-btn {
		font: inherit;
		font-size: var(--text-xs);
		padding: 4px 8px;
		background: none;
		border: none;
		color: var(--ink-2);
		cursor: pointer;
	}
	.lang-btn + .lang-btn {
		border-left: 1px solid var(--rule);
	}
	.lang-btn:hover {
		color: var(--ink);
	}
	.lang-btn[aria-pressed='true'] {
		background: var(--accent);
		color: var(--on-accent);
	}
</style>
