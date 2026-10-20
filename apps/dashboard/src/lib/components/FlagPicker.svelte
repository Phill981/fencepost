<script lang="ts">
	import {
		allFlags,
		clearFlag,
		customFlags,
		flags,
		openNewFlagModal,
		setFlag,
		setNote
	} from '$lib/flags.svelte';
	import type { TrafficEntry } from '$lib/types';
	import { ui } from '$lib/ui.svelte';
	import { t } from '$lib/i18n';

	let { entry, onremove }: { entry: TrafficEntry; onremove?: () => void } = $props();

	const flag = $derived(flags[entry.id]);
	// Touch customFlags so the chips re-render when a new group is created.
	const defs = $derived((customFlags.length, allFlags()));
</script>

<div class="flag-picker" role="group" aria-label={t('flagged.flag')}>
	{#each defs as d (d.id)}
		<button
			type="button"
			class="flag-choice"
			class:active={flag?.color === d.id}
			aria-pressed={flag?.color === d.id}
			style:--flag={d.css}
			onclick={() => setFlag(entry, d.id, ui.siteId)}
		>
			<span class="dot"></span>
			{d.label}
		</button>
	{/each}
	<button type="button" class="flag-choice" onclick={() => openNewFlagModal(entry)}>
		{t('flagPicker.custom')}
	</button>
	{#if flag}
		<button
			type="button"
			class="btn"
			onclick={() => {
				clearFlag(entry.id);
				onremove?.();
			}}
		>
			{t('flagPicker.remove')}
		</button>
	{/if}
</div>
{#if flag}
	<textarea
		class="input flag-note"
		rows="3"
		aria-label={t('flagPicker.noteLabel')}
		placeholder={t('flagPicker.note')}
		value={flag.note}
		oninput={(e) => setNote(entry.id, (e.currentTarget as HTMLTextAreaElement).value)}
	></textarea>
{/if}

<style>
	.flag-picker {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
		align-items: center;
	}
	.flag-choice {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-xs);
		padding: 5px 10px;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--bg-inset);
		color: var(--ink-2);
		cursor: pointer;
	}
	.flag-choice .dot {
		width: 9px;
		height: 9px;
		border-radius: 50%;
		background: var(--flag);
	}
	.flag-choice.active {
		border-color: var(--flag);
		color: var(--ink);
	}
	.flag-note {
		margin-top: 8px;
		width: 100%;
		resize: vertical;
		font-size: var(--text-sm);
	}
</style>
