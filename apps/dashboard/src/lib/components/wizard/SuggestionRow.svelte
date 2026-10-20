<script lang="ts">
	/**
	 * One editable suggestion in the wizard's step 2: the pattern (or "Site
	 * defaults"), its evidence line, an action dropdown per suggested group,
	 * and a Remove button.
	 */
	import type { Action } from '$lib/types';
	import { ACTIONS, ACTION_LABELS, FAMILY_GROUPS, GROUP_LABELS } from '$lib/types';
	import { t } from '$lib/i18n';
	import { KIND_LABELS, type Suggestion } from '$lib/wizard/suggest';

	let { suggestion, onremove }: { suggestion: Suggestion; onremove: () => void } = $props();

	const groups = $derived(FAMILY_GROUPS.filter((g) => suggestion.actions[g] !== undefined));
	const name = $derived(suggestion.pattern || t('wizard.siteDefaults'));
</script>

<div class="panel row">
	<div class="head">
		<span class="mono pattern">{name}</span>
		<span class="kind mono">{KIND_LABELS[suggestion.kind]}</span>
		{#if suggestion.kind !== 'default'}
			<span class="kind mono">{t(`policies.mode.${suggestion.mode}`)}</span>
		{/if}
		<span class="muted evidence">{suggestion.evidence}</span>
		<button
			class="btn btn-danger"
			aria-label={t('wizard.removeSuggestion', { name })}
			onclick={onremove}>{t('policies.remove')}</button
		>
	</div>
	<div class="overrides">
		{#each groups as g (g)}
			<label class="override">
				<small>{GROUP_LABELS[g]}</small>
				<select
					class="input mono"
					value={suggestion.actions[g]}
					onchange={(e) => (suggestion.actions[g] = e.currentTarget.value as Action)}
					aria-label={`${name}: ${GROUP_LABELS[g]}`}
				>
					{#each ACTIONS as a (a)}<option value={a}>{ACTION_LABELS[a]}</option>{/each}
				</select>
			</label>
		{/each}
	</div>
</div>

<style>
	.row {
		padding: 12px var(--gutter);
	}
	.head {
		display: flex;
		align-items: center;
		gap: 10px;
		margin-bottom: 10px;
	}
	.pattern {
		font-size: var(--text-md);
	}
	.kind {
		font-size: var(--text-xs);
		color: var(--ink-2);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		padding: 1px 6px;
		background: var(--bg-inset);
		flex: none;
	}
	.evidence {
		font-size: var(--text-sm);
		margin-left: auto;
	}
	.head .btn {
		flex: none;
	}
	.overrides {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
		gap: 8px;
	}
	.override {
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	.override select {
		width: 100%;
	}
</style>
