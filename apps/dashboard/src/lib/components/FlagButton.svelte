<script lang="ts">
	import { FLAG_CSS, FLAG_LABELS, type FlagColor } from '$lib/flags.svelte';

	let {
		color,
		title,
		onclick
	}: { color: FlagColor | null; title?: string; onclick?: (e: MouseEvent) => void } = $props();
</script>

<button
	type="button"
	class="flag-btn"
	class:set={color !== null}
	style:color={color ? FLAG_CSS[color] : undefined}
	title={title ??
		(color ? `Flagged: ${FLAG_LABELS[color]} — click to change` : 'Flag this request')}
	aria-label={color ? `Flag: ${FLAG_LABELS[color]}` : 'Flag this request'}
	{onclick}
>
	<svg
		viewBox="0 0 24 24"
		width="13"
		height="13"
		fill={color ? 'currentColor' : 'none'}
		stroke="currentColor"
		stroke-width="2"
		stroke-linecap="round"
		stroke-linejoin="round"
		aria-hidden="true"
	>
		<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z" />
		<line x1="4" y1="22" x2="4" y2="15" />
	</svg>
</button>

<style>
	.flag-btn {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 24px;
		height: 24px;
		padding: 0;
		border: none;
		border-radius: var(--radius);
		background: none;
		color: var(--rule);
		cursor: pointer;
	}
	.flag-btn:hover {
		background: var(--bg-inset);
		color: var(--ink-2);
	}
	.flag-btn.set:hover {
		filter: brightness(0.85);
	}
</style>
