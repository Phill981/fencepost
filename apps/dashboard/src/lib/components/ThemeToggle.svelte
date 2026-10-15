<script lang="ts">
	import { t } from '$lib/i18n';
	import { THEME_LABEL, THEME_NAME, THEME_ORDER, cycleTheme, theme } from '$lib/theme.svelte';

	const next = $derived(THEME_ORDER[(THEME_ORDER.indexOf(theme.choice) + 1) % THEME_ORDER.length]);
</script>

<button
	type="button"
	class="theme-toggle"
	onclick={cycleTheme}
	aria-label={t('theme.switchTo', { current: THEME_LABEL[theme.choice], next: THEME_NAME[next] })}
	title={t('theme.clickFor', { current: THEME_LABEL[theme.choice], next: THEME_NAME[next] })}
>
	<svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true">
		{#if theme.choice === 'light'}
			<!-- sun -->
			<circle cx="8" cy="8" r="3" fill="none" stroke="currentColor" stroke-width="1.5" />
			<path
				d="M8 1v2M8 13v2M1 8h2M13 8h2M3.05 3.05l1.4 1.4M11.55 11.55l1.4 1.4M3.05 12.95l1.4-1.4M11.55 4.45l1.4-1.4"
				stroke="currentColor"
				stroke-width="1.5"
				stroke-linecap="round"
			/>
		{:else if theme.choice === 'dark'}
			<!-- moon -->
			<path
				d="M13.5 9.6A5.5 5.5 0 0 1 6.4 2.5a5.5 5.5 0 1 0 7.1 7.1Z"
				fill="none"
				stroke="currentColor"
				stroke-width="1.5"
				stroke-linejoin="round"
			/>
		{:else}
			<!-- auto: half-filled disc -->
			<circle cx="8" cy="8" r="5.5" fill="none" stroke="currentColor" stroke-width="1.5" />
			<path d="M8 2.5a5.5 5.5 0 0 1 0 11Z" fill="currentColor" />
		{/if}
	</svg>
</button>

<style>
	.theme-toggle {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		flex: none;
		width: 28px;
		height: 28px;
		padding: 0;
		color: var(--ink-2);
		background: var(--bg-inset);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		cursor: pointer;
	}
	.theme-toggle:hover {
		color: var(--ink);
		border-color: var(--ink-2);
	}
</style>
