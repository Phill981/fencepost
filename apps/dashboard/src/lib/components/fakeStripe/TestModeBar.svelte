<script lang="ts">
	import LanguageSwitch from '$lib/components/LanguageSwitch.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { t } from '$lib/i18n';

	let { what }: { what: string } = $props();
</script>

<div class="test-bar" role="note">
	<span class="tag tag-warn">{t('fs.testMode')}</span>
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
		padding: 10px 24px;
		border-bottom: 1px dashed color-mix(in srgb, var(--warn) 50%, transparent);
		background: var(--warn-tint);
	}
	.spacer {
		flex: 1;
	}
</style>
