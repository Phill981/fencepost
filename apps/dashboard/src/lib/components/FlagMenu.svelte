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
	import { t } from '$lib/i18n';
	import { tick } from 'svelte';

	let { entry }: { entry: TrafficEntry } = $props();

	const current = $derived(flags[entry.id]?.color ?? null);
	// Touch customFlags so the menu re-renders when a new group is created.
	const defs = $derived((customFlags.length, allFlags()));

	let open = $state(false);
	let menuX = $state(0);
	let menuY = $state(0);
	let anchor: HTMLSpanElement | undefined = $state();
	let menuEl: HTMLDivElement | undefined = $state();

	const items = () => [...(menuEl?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [])];

	async function toggle(e: MouseEvent) {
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
		await tick();
		items()[0]?.focus();
	}

	/** Close and hand focus back to the flag button. */
	function close() {
		open = false;
		anchor?.querySelector('button')?.focus();
	}

	function pick(flagId: string) {
		setFlag(entry, flagId, ui.siteId);
		close();
	}

	function onkeydown(e: KeyboardEvent) {
		if (open && e.key === 'Escape') {
			e.stopPropagation();
			close();
		}
	}

	/* Menu keyboard model: arrows/Home/End move, Tab closes. */
	function onMenuKeydown(e: KeyboardEvent) {
		const list = items();
		const i = list.indexOf(document.activeElement as HTMLElement);
		let next: number | null = null;
		if (e.key === 'ArrowDown') next = (i + 1) % list.length;
		else if (e.key === 'ArrowUp') next = (i - 1 + list.length) % list.length;
		else if (e.key === 'Home') next = 0;
		else if (e.key === 'End') next = list.length - 1;
		else if (e.key === 'Tab') {
			open = false;
			return;
		}
		if (next === null) return;
		e.preventDefault();
		list[next]?.focus();
	}
</script>

<svelte:window {onkeydown} />

<span bind:this={anchor} class="anchor">
	<FlagButton def={current ? flagDef(current) : null} expanded={open} onclick={toggle} />
</span>

{#if open}
	<!-- Transparent full-screen closer behind the menu (button for a11y). -->
	<button
		type="button"
		class="backdrop"
		tabindex="-1"
		aria-label={t('flagMenu.close')}
		onclick={(e) => {
			e.stopPropagation();
			open = false;
		}}
	></button>
	<!-- stopPropagation: clicks in the menu must not open the row drawer -->
	<div
		class="menu"
		role="menu"
		tabindex="-1"
		aria-label={t('flagMenu.label')}
		bind:this={menuEl}
		style:left={`${menuX}px`}
		style:top={`${menuY}px`}
		onclick={(e) => e.stopPropagation()}
		onkeydown={onMenuKeydown}
	>
		{#each defs as d (d.id)}
			<button
				type="button"
				role="menuitemradio"
				aria-checked={current === d.id}
				class="item"
				onclick={() => pick(d.id)}
			>
				<span class="dot" style:--flag={d.css}></span>
				{d.label}
				{#if current === d.id}<span class="check" aria-hidden="true">✓</span>{/if}
			</button>
		{/each}
		<div class="rule" role="separator"></div>
		<button
			type="button"
			role="menuitem"
			class="item"
			onclick={() => {
				open = false;
				openNewFlagModal(entry);
			}}
		>
			<span class="plus" aria-hidden="true">+</span>
			{t('flagMenu.newCustom')}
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
				{t('flagMenu.remove')}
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
		min-width: 190px;
		padding: 6px;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: 12px;
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-md);
		animation: pop-in var(--dur-fast) var(--ease) both;
	}
	.item {
		display: flex;
		align-items: center;
		gap: 8px;
		width: 100%;
		height: 32px;
		padding: 0 10px;
		border: none;
		border-radius: 8px;
		background: none;
		color: var(--ink);
		font-size: var(--text-sm);
		font-weight: 500;
		text-align: left;
		cursor: pointer;
	}
	.item:hover {
		background: var(--ink-soft);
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
		margin: 6px 0;
		background: var(--border);
	}
</style>
