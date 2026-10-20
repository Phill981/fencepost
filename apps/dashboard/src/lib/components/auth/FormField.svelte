<script lang="ts" module>
	/** aria-describedby for a control inside `FormField` with this `id`. */
	export function describedBy(id: string, hint?: string | null, error?: string | null) {
		return (
			[hint ? `${id}-hint` : '', error ? `${id}-error` : ''].filter(Boolean).join(' ') || undefined
		);
	}
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import { t } from '$lib/i18n';

	/* Label, control, hint and the inline error under it. The error region
	   is always present (aria-live) so screen readers hear it appear. */
	let {
		id,
		label,
		hint = null,
		error = null,
		optional = false,
		children
	}: {
		id: string;
		label: string;
		hint?: string | null;
		error?: string | null;
		optional?: boolean;
		children: Snippet;
	} = $props();
</script>

<div class="form-field" class:has-error={!!error}>
	<label class="ff-label" for={id}
		>{label}{#if optional}<span class="opt">&nbsp;· {t('reg.optional')}</span>{/if}</label
	>
	{@render children()}
	{#if hint}<p class="ff-hint" id="{id}-hint">{hint}</p>{/if}
	<p class="ff-error" id="{id}-error" aria-live="polite">{error ?? ''}</p>
</div>

<style>
	.form-field {
		display: flex;
		flex-direction: column;
		gap: 6px;
		margin-bottom: 14px;
		min-width: 0;
	}
	.ff-label {
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink);
	}
	.opt {
		font-weight: 400;
		color: var(--ink-2);
	}
	.form-field :global(.input) {
		width: 100%;
		height: 40px;
	}
	.ff-hint {
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		line-height: 1.45;
	}
	.ff-error {
		margin: 0;
		font-size: var(--text-xs);
		color: var(--block-text, var(--block));
		line-height: 1.45;
	}
	/* Kept in the tree (a live region must exist before it speaks); empty, it
	   takes no room. */
	.ff-error:empty {
		margin-top: -6px;
	}
</style>
