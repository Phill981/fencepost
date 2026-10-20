<script lang="ts" generics="T extends string">
	import { t } from '$lib/i18n';

	/* Pills that are real radios (one choice) or checkboxes (several): native
	   keyboard and screen-reader behaviour, drawn as chips. */
	let {
		name,
		legend,
		options,
		multiple = false,
		value = $bindable(null),
		values = $bindable([]),
		hint = null,
		error = null,
		optional = false
	}: {
		name: string;
		legend: string;
		options: { value: T; label: string }[];
		multiple?: boolean;
		value?: T | null;
		values?: T[];
		hint?: string | null;
		error?: string | null;
		optional?: boolean;
	} = $props();

	function toggle(v: T, checked: boolean) {
		values = checked ? [...values.filter((x) => x !== v), v] : values.filter((x) => x !== v);
	}
	const describedby = $derived(
		[hint ? `${name}-hint` : '', error ? `${name}-error` : ''].filter(Boolean).join(' ') ||
			undefined
	);
</script>

<fieldset
	class="choices"
	aria-describedby={describedby}
	aria-invalid={!multiple && error ? true : undefined}
	role={multiple ? 'group' : 'radiogroup'}
>
	<legend
		>{legend}{#if optional}<span class="opt">&nbsp;· {t('reg.optional')}</span>{/if}</legend
	>
	<div class="pills">
		{#each options as o (o.value)}
			<label class="pill" class:checked={multiple ? values.includes(o.value) : value === o.value}>
				{#if multiple}
					<input
						type="checkbox"
						{name}
						value={o.value}
						checked={values.includes(o.value)}
						onchange={(e) => toggle(o.value, e.currentTarget.checked)}
					/>
				{:else}
					<input type="radio" {name} value={o.value} bind:group={value} />
				{/if}
				<span>{o.label}</span>
			</label>
		{/each}
	</div>
	{#if hint}<p class="hint" id="{name}-hint">{hint}</p>{/if}
	<p class="err" id="{name}-error" aria-live="polite">{error ?? ''}</p>
</fieldset>

<style>
	.choices {
		border: none;
		margin: 0 0 16px;
		padding: 0;
		min-width: 0;
	}
	legend {
		padding: 0;
		margin-bottom: 8px;
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.opt {
		font-weight: 400;
		color: var(--ink-2);
	}
	.pills {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
	}
	.pill {
		position: relative;
		display: inline-flex;
		align-items: center;
		height: 34px;
		padding: 0 14px;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink);
		background: var(--surface);
		border: 1px solid var(--border-strong);
		border-radius: var(--radius-pill);
		cursor: pointer;
		transition:
			border-color var(--dur-fast) var(--ease),
			background var(--dur-fast) var(--ease);
	}
	.pill:hover {
		border-color: var(--ink-2);
	}
	.pill.checked {
		border-color: var(--accent);
		background: var(--accent-soft);
		color: var(--accent-text);
	}
	.pill input {
		position: absolute;
		opacity: 0;
		inset: 0;
		margin: 0;
		cursor: pointer;
	}
	.pill:has(input:focus-visible) {
		box-shadow: 0 0 0 3px var(--accent-ring);
	}
	.hint {
		margin: 8px 0 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.err {
		margin: 6px 0 0;
		font-size: var(--text-xs);
		color: var(--block-text);
	}
	.err:empty {
		margin: 0;
	}
</style>
