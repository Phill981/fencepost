<script lang="ts">
	import {
		CUSTOM_FLAG_PALETTE,
		addCustomFlag,
		closeNewFlagModal,
		flagUi,
		setFlag
	} from '$lib/flags.svelte';
	import { ui } from '$lib/ui.svelte';
	import { t } from '$lib/i18n';
	import { focusTrap } from '$lib/a11y/focusTrap';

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
	<button
		type="button"
		class="backdrop"
		tabindex="-1"
		aria-label={t('common.cancel')}
		onclick={cancel}
	></button>
	<div
		class="modal"
		role="dialog"
		aria-modal="true"
		aria-labelledby="new-flag-title"
		aria-describedby="new-flag-hint"
		use:focusTrap
	>
		<h2 id="new-flag-title">{t('newFlag.title')}</h2>
		<p class="hint" id="new-flag-hint">{t('newFlag.hint')}</p>
		<!-- svelte-ignore a11y_autofocus -->
		<input
			class="input"
			type="text"
			aria-label={t('newFlag.name')}
			placeholder={t('newFlag.placeholder')}
			maxlength="40"
			bind:value={name}
			autofocus
			onkeydown={(e) => e.key === 'Enter' && create()}
		/>
		<div class="swatches" role="radiogroup" aria-label={t('newFlag.color')}>
			{#each CUSTOM_FLAG_PALETTE as c, i (c)}
				<button
					type="button"
					class="swatch"
					class:active={css === c}
					style:--flag={c}
					role="radio"
					aria-checked={css === c}
					aria-label={t('newFlag.colorN', { n: i + 1 })}
					onclick={() => (css = c)}
				></button>
			{/each}
		</div>
		<div class="actions">
			<button type="button" class="btn" onclick={cancel}>{t('common.cancel')}</button>
			<button type="button" class="btn btn-primary" disabled={!name.trim()} onclick={create}>
				{t('newFlag.create')}
			</button>
		</div>
	</div>
{/if}

<style>
	.backdrop {
		position: fixed;
		inset: 0;
		z-index: 70;
		background: var(--scrim);
		backdrop-filter: blur(4px);
		-webkit-backdrop-filter: blur(4px);
		border: none;
		padding: 0;
		margin: 0;
		cursor: default;
		animation: fade-in var(--dur) var(--ease) both;
	}
	.modal {
		position: fixed;
		z-index: 71;
		top: 50%;
		left: 50%;
		translate: -50% -50%;
		width: min(400px, calc(100vw - 32px));
		padding: 24px;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-xl);
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-lg);
		display: flex;
		flex-direction: column;
		gap: 14px;
		animation: pop-in var(--dur) var(--ease) both;
	}
	.modal h2 {
		font-size: var(--text-lg);
		letter-spacing: -0.015em;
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
		width: 26px;
		height: 26px;
		border-radius: 50%;
		border: 2px solid transparent;
		background: var(--flag);
		cursor: pointer;
		transition:
			transform var(--dur-fast) var(--ease),
			box-shadow var(--dur-fast) var(--ease);
	}
	.swatch:hover {
		transform: scale(1.08);
	}
	.swatch.active {
		border-color: var(--surface);
		box-shadow: 0 0 0 2px var(--ink);
	}
	.actions {
		display: flex;
		justify-content: flex-end;
		gap: 8px;
	}
</style>
