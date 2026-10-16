<script lang="ts">
	import LanguageSwitch from '$lib/components/LanguageSwitch.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { t } from '$lib/i18n';

	let { what }: { what: string } = $props();
</script>

<div class="test-bar" role="note">
	<span class="tag mono">{t('fs.testMode')}</span>
	<span class="muted">{t('fs.simulated', { what })}</span>
	<span class="spacer"></span>
	<LanguageSwitch compact />
	<ThemeToggle />
</div>

<style>
	.test-bar {
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 8px 24px;
		border-bottom: 1px dashed var(--warn);
		background: var(--bg-panel);
	}
	.tag {
		color: var(--warn);
		border: 1px solid var(--warn);
		border-radius: var(--radius);
		padding: 2px 8px;
		font-size: var(--text-xs);
		font-weight: 600;
		white-space: nowrap;
	}
	.spacer {
		flex: 1;
	}
</style>
