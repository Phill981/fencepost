<script lang="ts">
	import FlagButton from './FlagButton.svelte';
	import {
		allFlags,
		clearFlag,
		customFlags,
		flagDef,
		flags,
		openNewFlagModal,
		setFlag
	} from '$lib/flags.svelte';
	import type { TrafficEntry } from '$lib/types';
	import { ui } from '$lib/ui.svelte';

	let { entry }: { entry: TrafficEntry } = $props();

	const current = $derived(flags[entry.id]?.color ?? null);
	// Touch customFlags so the menu re-renders when a new group is created.
	const defs = $derived((customFlags.length, allFlags()));

	let open = $state(false);
	let menuX = $state(0);
	let menuY = $state(0);

	function toggle(e: MouseEvent) {
		e.stopPropagation();
		if (open) {
			open = false;
			return;
		}
		// position: fixed, so the menu is not clipped by the table's overflow
		const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
		menuX = rect.left;
		menuY = rect.bottom + 4;
		open = true;
	}

	function pick(flagId: string) {
		setFlag(entry, flagId, ui.siteId);
		open = false;
	}

	function onkeydown(e: KeyboardEvent) {
		if (open && e.key === 'Escape') open = false;
	}
</script>

<svelte:window {onkeydown} />

<FlagButton def={current ? flagDef(current) : null} onclick={toggle} />

{#if open}
	<!-- Transparent full-screen closer behind the menu (button for a11y). -->
	<button
		type="button"
		class="backdrop"
		aria-label="Close flag menu"
		onclick={(e) => {
			e.stopPropagation();
			open = false;
		}}
	></button>
	<!-- stopPropagation: clicks in the menu must not open the row drawer -->
	<!-- svelte-ignore a11y_click_events_have_key_events -->
	<div
		class="menu"
		role="menu"
		tabindex="-1"
		style:left={`${menuX}px`}
		style:top={`${menuY}px`}
		onclick={(e) => e.stopPropagation()}
	>
		{#each defs as d (d.id)}
			<button type="button" role="menuitem" class="item" onclick={() => pick(d.id)}>
				<span class="dot" style:--flag={d.css}></span>
				{d.label}
				{#if current === d.id}<span class="check">✓</span>{/if}
			</button>
		{/each}
		<div class="rule"></div>
		<button
			type="button"
			role="menuitem"
			class="item"
			onclick={() => {
				open = false;
				openNewFlagModal(entry);
			}}
		>
			<span class="plus">+</span> New custom flag…
		</button>
		{#if current}
			<button
				type="button"
				role="menuitem"
				class="item remove"
				onclick={() => {
					clearFlag(entry.id);
					open = false;
				}}
			>
				Remove flag
			</button>
		{/if}
	</div>
{/if}

<style>
	.backdrop {
		position: fixed;
		inset: 0;
		z-index: 60;
		background: transparent;
		border: none;
		padding: 0;
		margin: 0;
		cursor: default;
	}
	.menu {
		position: fixed;
		z-index: 61;
		min-width: 180px;
		padding: 4px;
		background: var(--bg);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		box-shadow: 0 8px 24px rgba(0, 0, 0, 0.14);
	}
	.item {
		display: flex;
		align-items: center;
		gap: 8px;
		width: 100%;
		padding: 6px 8px;
		border: none;
		border-radius: var(--radius);
		background: none;
		color: var(--ink);
		font-size: var(--text-sm);
		text-align: left;
		cursor: pointer;
	}
	.item:hover {
		background: var(--bg-inset);
	}
	.item.remove {
		color: var(--ink-2);
	}
	.dot {
		width: 9px;
		height: 9px;
		border-radius: 50%;
		background: var(--flag);
		flex: none;
	}
	.plus {
		width: 9px;
		text-align: center;
		color: var(--ink-2);
		flex: none;
	}
	.check {
		margin-left: auto;
		color: var(--ink-2);
	}
	.rule {
		height: 1px;
		margin: 4px 0;
		background: var(--rule);
	}
</style>
