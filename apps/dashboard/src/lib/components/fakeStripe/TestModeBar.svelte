<script lang="ts">
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';

	let { what }: { what: string } = $props();
</script>

<div class="test-bar" role="note">
	<span class="tag mono">TEST MODE – no real payment</span>
	<span class="muted"
		>{what} is simulated by Fencepost's offline Stripe gateway. Use a Stripe test card; real cards are
		refused.</span
	>
	<span class="spacer"></span>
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
