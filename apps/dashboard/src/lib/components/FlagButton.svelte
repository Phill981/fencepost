<script lang="ts">
	import type { FlagDef } from '$lib/flags.svelte';

	let {
		def,
		title,
		onclick
	}: { def: FlagDef | null; title?: string; onclick?: (e: MouseEvent) => void } = $props();
</script>

<button
	type="button"
	class="flag-btn"
	class:set={def !== null}
	style:color={def ? def.css : undefined}
	title={title ?? (def ? `Flagged: ${def.label} — click to change` : 'Flag this request')}
	aria-label={def ? `Flag: ${def.label}` : 'Flag this request'}
	aria-haspopup="menu"
	{onclick}
>
	<svg
		viewBox="0 0 24 24"
		width="13"
		height="13"
		fill={def ? 'currentColor' : 'none'}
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
