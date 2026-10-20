<script lang="ts">
	/**
	 * Monitor→Enforce wizard: rule-based policy suggestions from observed
	 * traffic, reviewed and published in three steps. Renders its own
	 * "Suggest policies" trigger button plus a right-side drawer.
	 */
	import { api } from '$lib/api';
	import type { Family, FamilyGroup, ObservedRoute, PolicyDoc } from '$lib/types';
	import { GROUP_LABELS } from '$lib/types';
	import { fmtNum } from '$lib/utils/format';
	import { diffPolicy } from '$lib/utils/diff';
	import EmptyState from '$lib/components/EmptyState.svelte';
	import {
		applySuggestions,
		buildSuggestedPolicy,
		classifyRoute,
		deriveGroupMix,
		KIND_LABELS,
		mixSummary,
		type Suggestion
	} from '$lib/wizard/suggest';
	import SuggestionRow from './SuggestionRow.svelte';
	import { focusTrap } from '$lib/a11y/focusTrap';
	import { t, type MessageKey } from '$lib/i18n';
	import { fmtPct } from '$lib/utils/format';

	let { onpublished }: { onpublished?: (published: PolicyDoc) => void } = $props();

	const STEPS: MessageKey[] = ['wizard.step0', 'wizard.step1', 'wizard.step2'];

	let open = $state(false);
	let step = $state(0); // index into STEPS
	let loading = $state(false);
	let publishing = $state(false);
	let introDismissed = $state(false);
	let modeChoice: 'keep' | 'enforce' = $state('keep');

	let current: PolicyDoc | null = $state(null);
	let observed: ObservedRoute[] = $state([]);
	let families: Family[] = $state([]);
	let volumes: Partial<Record<FamilyGroup, number>> = $state({});
	let suggestions: Suggestion[] = $state([]);

	async function openWizard() {
		open = true;
		step = 0;
		modeChoice = 'keep';
		loading = true;
		const [p, o, f, v] = await Promise.all([
			api.policy(),
			api.observedRoutes(),
			api.families(),
			api.groupVolumes()
		]);
		current = p;
		observed = [...o].sort((a, b) => b.requestsPerDay - a.requestsPerDay);
		families = f;
		volumes = v;
		suggestions = buildSuggestedPolicy(p, o, f, v).suggestions;
		loading = false;
	}

	function close() {
		open = false;
	}

	function onkeydown(e: KeyboardEvent) {
		if (e.key === 'Escape' && open) {
			e.stopPropagation();
			close();
		}
	}

	// Step 1 rows: shape + a derived (estimated) family-group mix per route.
	const routeRows = $derived(
		observed.map((route) => ({
			route,
			kind: classifyRoute(route.pattern),
			top: mixSummary(deriveGroupMix(route.pattern, families, volumes)).slice(0, 2)
		}))
	);

	// Step 3: the accepted suggestions merged into a copy of the live policy.
	const merged = $derived(
		current
			? applySuggestions(
					$state.snapshot(current) as PolicyDoc,
					$state.snapshot(suggestions) as Suggestion[],
					modeChoice
				)
			: null
	);
	const changes = $derived(current && merged ? diffPolicy(current, merged, volumes) : []);

	async function publish() {
		if (!merged || publishing) return;
		publishing = true;
		try {
			const result = await api.savePolicy(merged);
			onpublished?.(result);
			close();
		} finally {
			publishing = false;
		}
	}
</script>

<svelte:window {onkeydown} />

<button class="btn" onclick={openWizard} aria-haspopup="dialog">{t('wizard.open')}</button>

{#if open}
	<button class="overlay" tabindex="-1" aria-label={t('wizard.close')} onclick={close}></button>
	<div class="drawer" role="dialog" aria-modal="true" aria-labelledby="wizard-title" use:focusTrap>
		<header>
			<h2 id="wizard-title">{t('wizard.open')}</h2>
			<ol class="steps" aria-label={t('wizard.steps')}>
				{#each STEPS as label, i (label)}
					<li
						class="step mono"
						class:active={i === step}
						aria-current={i === step ? 'step' : undefined}
					>
						{i + 1} · {t(label)}
					</li>
				{/each}
			</ol>
			<button class="btn" onclick={close}>{t('drawer.escClose')}</button>
		</header>

		<div class="body">
			{#if !introDismissed}
				<p class="intro panel-inset">
					<span>
						{t('wizard.intro1')} <strong>{t('wizard.introRule')}</strong>
						{t('wizard.intro2')}
					</span>
					<button
						class="btn"
						onclick={() => (introDismissed = true)}
						aria-label={t('wizard.dismissIntro')}>{t('wizard.dismiss')}</button
					>
				</p>
			{/if}

			{#if loading}
				<p class="muted" role="status">{t('wizard.loading')}</p>
			{:else if observed.length === 0}
				<EmptyState title={t('wizard.empty')} body={t('wizard.emptyBody')} />
			{:else if step === 0}
				<p class="muted lede">
					{t('wizard.lede0', { n: observed.length })}
				</p>
				<table class="data">
					<thead>
						<tr>
							<th>{t('wizard.route')}</th>
							<th>{t('wizard.shape')}</th>
							<th>{t('wizard.reqDay')}</th>
							<th>{t('wizard.who')}</th>
						</tr>
					</thead>
					<tbody>
						{#each routeRows as row (row.route.pattern)}
							<tr>
								<td class="mono">{row.route.pattern}</td>
								<td class="mono">{KIND_LABELS[row.kind]}</td>
								<td class="mono">{fmtNum(row.route.requestsPerDay)}</td>
								<td class="mono muted">
									{row.top
										.map((m) => `${fmtPct(m.pct)} ${GROUP_LABELS[m.group].toLowerCase()}`)
										.join(' · ')}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			{:else if step === 1}
				<p class="muted lede">
					{t('wizard.lede1', { count: suggestions.length })}
				</p>
				<div class="rows">
					{#each suggestions as suggestion, i (suggestion.kind + suggestion.pattern)}
						<SuggestionRow {suggestion} onremove={() => suggestions.splice(i, 1)} />
					{/each}
					{#if suggestions.length === 0}
						<p class="muted">{t('wizard.allRemoved')}</p>
					{/if}
				</div>
			{:else if current && merged}
				<fieldset class="mode-choice">
					<legend class="muted">{t('wizard.modeLegend')}</legend>
					<label class="choice panel" class:selected={modeChoice === 'keep'}>
						<input type="radio" name="wizard-mode" value="keep" bind:group={modeChoice} />
						<span>
							<strong>{t('wizard.keep')}</strong>
							{t('wizard.keepBody')}
						</span>
					</label>
					<label class="choice panel" class:selected={modeChoice === 'enforce'}>
						<input type="radio" name="wizard-mode" value="enforce" bind:group={modeChoice} />
						<span>
							<strong>{t('wizard.enforce')}</strong>
							{t('wizard.enforceBody')}
						</span>
					</label>
				</fieldset>

				{#if changes.length > 0}
					<div class="diff panel-inset">
						<h3>{t('wizard.changes')}</h3>
						<ul>
							{#each changes as line (line)}
								<li>{line}</li>
							{/each}
						</ul>
					</div>
				{:else}
					<p class="muted">{t('wizard.noChanges')}</p>
				{/if}
			{/if}
		</div>

		{#if !loading && observed.length > 0}
			<footer>
				<button class="btn" onclick={() => (step -= 1)} disabled={step === 0}
					>{t('common.back')}</button
				>
				{#if step < 2}
					<button
						class="btn btn-primary"
						onclick={() => (step += 1)}
						disabled={step === 1 && suggestions.length === 0}>{t('common.next')}</button
					>
				{:else}
					<button
						class="btn btn-primary"
						onclick={publish}
						disabled={!current || changes.length === 0 || publishing}
						>{publishing
							? t('wizard.publishing')
							: t('policies.publish', { version: String((current?.version ?? 0) + 1) })}</button
					>
				{/if}
			</footer>
		{/if}
	</div>
{/if}

<style>
	.overlay {
		position: fixed;
		inset: 0;
		background: var(--scrim);
		backdrop-filter: blur(4px);
		-webkit-backdrop-filter: blur(4px);
		border: none;
		cursor: default;
		z-index: 40;
		animation: fade-in var(--dur) var(--ease) both;
	}
	.drawer {
		position: fixed;
		top: 12px;
		right: 12px;
		bottom: 12px;
		width: min(760px, 94vw);
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-lg);
		z-index: 50;
		display: flex;
		flex-direction: column;
		animation: slide-in-right var(--dur) var(--ease) both;
	}
	header {
		min-height: 60px;
		display: flex;
		align-items: center;
		gap: var(--gutter);
		padding: 0 20px;
		border-bottom: 1px solid var(--border);
		flex: none;
	}
	header .btn {
		margin-left: auto;
	}
	.steps {
		display: flex;
		gap: 12px;
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.step {
		font-size: var(--text-xs);
		font-weight: 500;
		color: var(--ink-2);
		padding: 3px 10px;
		border-radius: var(--radius-pill);
	}
	.step.active {
		color: var(--accent-text);
		background: var(--accent-tint);
	}
	.body {
		padding: 20px;
		overflow-y: auto;
		flex: 1;
	}
	.intro {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
		padding: 8px 12px;
		font-size: var(--text-sm);
		margin-bottom: var(--gutter);
	}
	.lede {
		font-size: var(--text-sm);
		margin-bottom: 12px;
		max-width: 64ch;
	}
	table.data {
		background: var(--bg-inset);
	}
	.rows {
		display: flex;
		flex-direction: column;
		gap: var(--gutter);
	}
	.mode-choice {
		border: none;
		margin: 0 0 var(--gutter);
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.mode-choice legend {
		font-size: var(--text-sm);
		margin-bottom: 8px;
		padding: 0;
	}
	.choice {
		display: flex;
		align-items: flex-start;
		gap: 10px;
		padding: 10px 12px;
		font-size: var(--text-sm);
		cursor: pointer;
	}
	.choice input {
		margin-top: 2px;
	}
	.choice.selected {
		border-color: var(--accent);
	}
	.diff {
		padding: var(--gutter);
		border-color: var(--accent);
	}
	.diff h3 {
		margin-bottom: 8px;
	}
	.diff ul {
		list-style: none;
		margin: 0;
		padding: 0;
		font-size: var(--text-sm);
	}
	.diff li {
		padding: 4px 0;
		border-bottom: 1px solid var(--border);
	}
	.diff li:last-child {
		border-bottom: none;
	}
	footer {
		display: flex;
		justify-content: space-between;
		gap: 8px;
		padding: 12px var(--gutter);
		border-top: 1px solid var(--border);
		flex: none;
	}
</style>
