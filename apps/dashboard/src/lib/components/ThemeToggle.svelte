<script lang="ts">
	import Icon from '$lib/components/Icon.svelte';
	import { t } from '$lib/i18n';
	import { THEME_LABEL, THEME_NAME, THEME_ORDER, cycleTheme, theme } from '$lib/theme.svelte';

	const next = $derived(THEME_ORDER[(THEME_ORDER.indexOf(theme.choice) + 1) % THEME_ORDER.length]);
</script>

<button
	type="button"
	class="btn btn-ghost btn-icon theme-toggle"
	onclick={cycleTheme}
	aria-label={t('theme.switchTo', { current: THEME_LABEL[theme.choice], next: THEME_NAME[next] })}
	title={t('theme.clickFor', { current: THEME_LABEL[theme.choice], next: THEME_NAME[next] })}
>
	{#if theme.choice === 'light'}
		<Icon name="sun" size={16} />
	{:else if theme.choice === 'dark'}
		<Icon name="moon" size={16} />
	{:else}
		<Icon name="auto" size={16} />
	{/if}
</button>

<style>
	.theme-toggle {
		width: 32px;
		height: 32px;
		border-radius: var(--radius);
	}
</style>
