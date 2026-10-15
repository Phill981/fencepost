<script lang="ts">
	import {
		CUSTOM_FLAG_PALETTE,
		addCustomFlag,
		closeNewFlagModal,
		flagUi,
		setFlag
	} from '$lib/flags.svelte';
	import { ui } from '$lib/ui.svelte';

	let name = $state('');
	let css = $state<string>(CUSTOM_FLAG_PALETTE[0]);

	const open = $derived(flagUi.pendingEntry !== null);

	function create() {
		const label = name.trim();
		if (!label) return;
		const def = addCustomFlag(label, css);
		if (flagUi.pendingEntry) setFlag(flagUi.pendingEntry, def.id, ui.siteId);
		name = '';
		css = CUSTOM_FLAG_PALETTE[0];
		closeNewFlagModal();
	}

	function cancel() {
		name = '';
		closeNewFlagModal();
	}

	function onkeydown(e: KeyboardEvent) {
		if (!open) return;
		if (e.key === 'Escape') cancel();
	}
</script>

<svelte:window {onkeydown} />

{#if open}
	<button type="button" class="backdrop" aria-label="Cancel" onclick={cancel}></button>
	<div class="modal" role="dialog" aria-modal="true" aria-label="New custom flag">
		<h2>New custom flag</h2>
		<p class="hint">
			Custom flags are your own review groups — they show up in the flag menu and as filters in
			Traffic and Flagged.
		</p>
		<!-- svelte-ignore a11y_autofocus -->
		<input
			class="input"
			type="text"
			placeholder="Name, e.g. “rate-limit candidates”"
			maxlength="40"
			bind:value={name}
			autofocus
			onkeydown={(e) => e.key === 'Enter' && create()}
		/>
		<div class="swatches" role="radiogroup" aria-label="Color">
			{#each CUSTOM_FLAG_PALETTE as c (c)}
				<button
					type="button"
					class="swatch"
					class:active={css === c}
					style:--flag={c}
					role="radio"
					aria-checked={css === c}
					aria-label={`Color ${c}`}
					onclick={() => (css = c)}
				></button>
			{/each}
		</div>
		<div class="actions">
			<button type="button" class="btn" onclick={cancel}>Cancel</button>
			<button type="button" class="btn primary" disabled={!name.trim()} onclick={create}>
				Create & flag
			</button>
		</div>
	</div>
{/if}

<style>
	.backdrop {
		position: fixed;
		inset: 0;
		z-index: 70;
		background: rgba(0, 0, 0, 0.35);
		border: none;
		padding: 0;
		margin: 0;
		cursor: default;
	}
	.modal {
		position: fixed;
		z-index: 71;
		top: 50%;
		left: 50%;
		transform: translate(-50%, -50%);
		width: min(380px, calc(100vw - 32px));
		padding: 20px;
		background: var(--bg);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		box-shadow: 0 16px 48px rgba(0, 0, 0, 0.25);
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.hint {
		font-size: var(--text-xs);
		color: var(--ink-2);
		line-height: 1.5;
	}
	.swatches {
		display: flex;
		gap: 8px;
	}
	.swatch {
		width: 22px;
		height: 22px;
		border-radius: 50%;
		border: 2px solid transparent;
		background: var(--flag);
		cursor: pointer;
	}
	.swatch.active {
		border-color: var(--ink);
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
	}
	.btn.primary {
		background: var(--accent);
		border-color: var(--accent);
		color: var(--on-accent);
	}
	.btn.primary:disabled {
		opacity: 0.5;
	}
</style>
