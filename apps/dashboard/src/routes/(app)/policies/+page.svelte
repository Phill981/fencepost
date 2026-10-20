<script lang="ts">
	import { api } from '$lib/api';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type {
		Action,
		AllowlistEntry,
		FamilyGroup,
		ObservedRoute,
		PolicyAction,
		PolicyDoc
	} from '$lib/types';
	import {
		ACTIONS,
		CHARGEABLE_GROUPS,
		FAMILY_GROUPS,
		GROUP_LABELS,
		POLICY_ACTIONS
	} from '$lib/types';
	import { fmtNum } from '$lib/utils/format';
	import { diffPolicy } from '$lib/utils/diff';
	import SuggestWizard from '$lib/components/wizard/SuggestWizard.svelte';
	import { t, type MessageKey } from '$lib/i18n';
	import { tabKeydown } from '$lib/a11y/tabs';
	import { ACTION_LABELS } from '$lib/types';
	import UpgradeHint from '$lib/components/UpgradeHint.svelte';
	import { ApiError } from '$lib/api/request';
	import type { PlanGate } from '$lib/plans';
	import { lockedFor } from '$lib/plans/store.svelte';

	const TABS: { id: 'defaults' | 'routes' | 'allowlist'; label: MessageKey }[] = [
		{ id: 'defaults', label: 'policies.tabDefaults' },
		{ id: 'routes', label: 'policies.tabRoutes' },
		{ id: 'allowlist', label: 'policies.tabAllowlist' }
	];
	const TAB_IDS = TABS.map((x) => x.id);
	const modeLabel = (m: 'monitor' | 'enforce') => t(`policies.mode.${m}`);

	let saved: PolicyDoc | null = $state(null);
	let draft: PolicyDoc | null = $state(null);
	let volumes: Partial<Record<FamilyGroup, number>> = $state({});
	let observed: ObservedRoute[] = $state([]);
	let tab: 'defaults' | 'routes' | 'allowlist' = $state('defaults');
	let savedNotice = $state('');
	let saveError = $state('');
	let saveGate = $state<PlanGate | null>(null);
	/** Free is monitor-only: the server refuses enforce (402); turning enforce off stays possible. */
	const enforceLocked = $derived(lockedFor('enforce'));

	$effect(() => {
		api.policy().then((p) => {
			saved = p;
			draft = structuredClone(p);
		});
		api.groupVolumes().then((v) => (volumes = v));
		api.observedRoutes().then((r) => (observed = r));
	});

	const changes = $derived(saved && draft ? diffPolicy(saved, draft, volumes) : []);

	function setDefault(group: FamilyGroup, action: PolicyAction) {
		if (!draft) return;
		draft.default_actions[group] = action;
		if (action === 'charge') ensurePricing();
	}

	/* Pay-per-crawl (beta): "charge" needs a price. Choosing it seeds a visible,
	   editable default price that shows up in the pending-changes summary. */
	const chargeable = (g: FamilyGroup) => CHARGEABLE_GROUPS.includes(g);
	const usesCharge = $derived.by(() => {
		const d = draft as PolicyDoc | null;
		if (!d) return false;
		return (
			Object.values(d.default_actions).includes('charge') ||
			d.routes.some((r) => Object.values(r.actions).includes('charge'))
		);
	});

	function ensurePricing() {
		if (draft && draft.charge?.default_price_usd === undefined) {
			draft.charge = {
				...draft.charge,
				default_price_usd: 0.002,
				fallback: draft.charge?.fallback ?? 'block'
			};
		}
	}

	function moveRoute(i: number, dir: -1 | 1) {
		if (!draft) return;
		const j = i + dir;
		if (j < 0 || j >= draft.routes.length) return;
		[draft.routes[i], draft.routes[j]] = [draft.routes[j], draft.routes[i]];
	}

	function removeRoute(i: number) {
		draft?.routes.splice(i, 1);
	}

	// Routes seen in traffic that no rule covers yet — the add-rule picker.
	let adding = $state(false);
	let addPattern = $state('');
	const uncoveredRoutes = $derived(
		observed.filter((r) => !draft?.routes.some((rule) => rule.pattern === r.pattern))
	);

	function addRoute() {
		const pattern = addPattern.trim();
		if (!draft || !pattern) return;
		if (draft.routes.some((r) => r.pattern === pattern)) return; // one rule per pattern
		draft.routes.push({ pattern, mode: 'monitor', actions: {} });
		adding = false;
		addPattern = '';
	}

	let newAllowKind: AllowlistEntry['kind'] = $state('ua');
	let newAllowValue = $state('');

	function addAllow() {
		if (!draft || !newAllowValue.trim()) return;
		draft.allowlist.push({ kind: newAllowKind, value: newAllowValue.trim() });
		newAllowValue = '';
	}

	async function save() {
		if (!draft || !saved) return;
		const next = structuredClone($state.snapshot(draft)) as PolicyDoc;
		saveError = '';
		saveGate = null;
		let result: PolicyDoc;
		try {
			result = await api.savePolicy(next);
		} catch (e) {
			saveError = e instanceof Error ? e.message : String(e);
			saveGate = e instanceof ApiError ? e.gate : null;
			return;
		}
		saved = result;
		draft = structuredClone(result);
		savedNotice = t('policies.published', { version: String(result.version) });
		setTimeout(() => (savedNotice = ''), 6000);
	}

	function discard() {
		if (saved) draft = structuredClone($state.snapshot(saved)) as PolicyDoc;
	}
</script>

<PageHeader title={t('policies.title')} showRange={false}>
	{#snippet action()}
		<SuggestWizard
			onpublished={(p) => {
				saved = p;
				draft = structuredClone(p);
				savedNotice = t('policies.published', { version: String(p.version) });
				setTimeout(() => (savedNotice = ''), 6000);
			}}
		/>
		{#if draft}
			<label
				class="mode-toggle"
				class:monitor={draft.default_mode === 'monitor'}
				data-tour="policy-mode"
			>
				<span class="mode-text">{modeLabel(draft.default_mode)}</span>
				<input
					type="checkbox"
					class="switch"
					checked={draft.default_mode === 'enforce'}
					disabled={enforceLocked !== null && draft.default_mode !== 'enforce'}
					title={enforceLocked
						? t('plan.enforceLocked', { plan: t(`plan.name.${enforceLocked}`) })
						: undefined}
					onchange={(e) => {
						if (draft) draft.default_mode = e.currentTarget.checked ? 'enforce' : 'monitor';
					}}
					aria-label={t('policies.enforceSite')}
				/>
			</label>
		{/if}
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if savedNotice}
		<p class="notice-row" style="margin-bottom: 16px;" role="status">{savedNotice}</p>
	{/if}
	{#if enforceLocked}
		<div class="plan-hint">
			<UpgradeHint
				feature="enforce"
				text={t('plan.enforceLocked', { plan: t(`plan.name.${enforceLocked}`) })}
			/>
		</div>
	{/if}
	{#if saveError}
		<div class="plan-hint" role="alert">
			{#if saveGate}
				<UpgradeHint
					feature={saveGate.feature}
					required={saveGate.required_plan}
					text={saveError}
				/>
			{:else}
				<p class="notice-row save-error">{saveError}</p>
			{/if}
		</div>
	{/if}

	{#if draft && saved}
		<div class="tabs-row">
			<div class="tabs" role="tablist" aria-label={t('policies.tabs')}>
				{#each TABS as tb (tb.id)}
					<button
						class="tab"
						role="tab"
						id="tab-{tb.id}"
						aria-controls="policy-panel"
						aria-selected={tab === tb.id}
						tabindex={tab === tb.id ? 0 : -1}
						class:active={tab === tb.id}
						onclick={() => (tab = tb.id)}
						onkeydown={(e) => tabKeydown(e, TAB_IDS, tab, (id) => (tab = id))}>{t(tb.label)}</button
					>
				{/each}
			</div>
			<span class="muted version"
				>{t('policies.versionSite', { version: String(saved.version), site: saved.site })}</span
			>
		</div>

		<div role="tabpanel" id="policy-panel" aria-labelledby="tab-{tab}">
			{#if tab === 'defaults'}
				<div class="panel matrix-wrap" class:monitor={draft.default_mode === 'monitor'}>
					{#if draft.default_mode === 'monitor'}
						<p class="would-have" style="margin-bottom: 8px;">
							{t('policies.monitorBefore')} <strong>{t('policies.monitorWould')}</strong>{t(
								'policies.monitorAfter'
							)}
						</p>
					{/if}
					<table class="data matrix">
						<caption class="sr-only">{t('policies.matrixCaption')}</caption>
						<thead>
							<tr>
								<th>{t('policies.familyGroup')}</th>
								{#each POLICY_ACTIONS as a (a)}<th style="text-align: center;"
										>{ACTION_LABELS[a]}{#if a === 'charge'}&nbsp;<span class="tag tag-warn"
												>{t('policies.beta')}</span
											>{/if}</th
									>{/each}
							</tr>
						</thead>
						<tbody>
							{#each FAMILY_GROUPS as g (g)}
								<tr>
									<td>{GROUP_LABELS[g]}</td>
									{#each POLICY_ACTIONS as a (a)}
										<td style="text-align: center;">
											{#if a === 'charge' && !chargeable(g)}
												<span
													class="muted"
													title={g === 'search_engine'
														? t('policies.neverChargeSearch')
														: t('policies.onlyVerifiedBilled')}
													><span aria-hidden="true">—</span><span class="sr-only"
														>{t('policies.notAvailable')}</span
													></span
												>
											{:else}
												<input
													type="radio"
													name="default-{g}"
													value={a}
													checked={draft.default_actions[g] === a}
													onchange={() => setDefault(g, a)}
													aria-label={t('policies.matrixCell', {
														group: GROUP_LABELS[g],
														action: ACTION_LABELS[a]
													})}
												/>
											{/if}
										</td>
									{/each}
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
				{#if usesCharge || draft.charge}
					<div class="panel pricing">
						<h2>
							{t('policies.priceTitle')} <span class="tag tag-warn">{t('policies.beta')}</span>
						</h2>
						<p class="muted">
							{t('policies.price1')} <span class="mono">charge</span>{t('policies.price2')}
							<span class="mono">crawler-price</span>{t('policies.price3')}
							<span class="mono">crawler-max-price</span>{t('policies.price4')}
							<a href="/monetize">{t('policies.seeLedger')}</a>.
						</p>
						<div class="pricing-row">
							<label class="override">
								<small>{t('policies.defaultPrice')}</small>
								<input
									class="input mono"
									type="number"
									min="0.0001"
									max="1"
									step="0.0005"
									value={draft.charge?.default_price_usd ?? ''}
									oninput={(e) => {
										if (!draft) return;
										const v = e.currentTarget.valueAsNumber;
										draft.charge = {
											...draft.charge,
											default_price_usd: Number.isFinite(v) ? v : undefined
										};
									}}
									aria-label={t('policies.defaultPriceAria')}
								/>
							</label>
							<label class="override">
								<small>{t('policies.unverifiedOnCharge')}</small>
								<select
									class="input mono"
									value={draft.charge?.fallback ?? 'block'}
									onchange={(e) => {
										if (draft)
											draft.charge = { ...draft.charge, fallback: e.currentTarget.value as Action };
									}}
									aria-label={t('policies.fallbackAria')}
								>
									{#each ACTIONS as a (a)}<option value={a}>{ACTION_LABELS[a]}</option>{/each}
								</select>
							</label>
						</div>
					</div>
				{/if}
			{:else if tab === 'routes'}
				<div class="rules">
					{#each draft.routes as rule, i (i)}
						<div class="rule panel" class:monitor={rule.mode === 'monitor'}>
							<div class="rule-head">
								<span class="pattern-edit">
									<span class="mono pattern">{i + 1}.</span>
									<input
										class="input mono pattern"
										bind:value={rule.pattern}
										aria-label={t('policies.patternFor', { n: i + 1 })}
										placeholder="/blog/*"
									/>
								</span>
								<div class="rule-actions">
									<label class="mode-label">
										{modeLabel(rule.mode)}
										{#if rule.mode === 'monitor'}<span class="would-have"
												>{t('policies.wouldHaveParen')}</span
											>{/if}
										<input
											type="checkbox"
											class="switch"
											checked={rule.mode === 'enforce'}
											disabled={enforceLocked !== null && rule.mode !== 'enforce'}
											onchange={(e) =>
												(rule.mode = e.currentTarget.checked ? 'enforce' : 'monitor')}
											aria-label={t('policies.enforceRule', { pattern: rule.pattern })}
										/>
									</label>
									<button
										class="btn"
										onclick={() => moveRoute(i, -1)}
										disabled={i === 0}
										aria-label={t('policies.moveUp', { n: i + 1 })}>↑</button
									>
									<button
										class="btn"
										onclick={() => moveRoute(i, 1)}
										disabled={i === draft.routes.length - 1}
										aria-label={t('policies.moveDown', { n: i + 1 })}>↓</button
									>
									<button
										class="btn btn-danger"
										aria-label={t('policies.removeRule', { pattern: rule.pattern })}
										onclick={() => removeRoute(i)}>{t('policies.remove')}</button
									>
								</div>
							</div>
							<div class="overrides">
								{#each FAMILY_GROUPS as g (g)}
									<label class="override">
										<small>{GROUP_LABELS[g]}</small>
										<select
											class="input mono"
											aria-label={t('policies.overrideFor', {
												group: GROUP_LABELS[g],
												pattern: rule.pattern
											})}
											value={rule.actions[g] ?? ''}
											onchange={(e) => {
												const v = e.currentTarget.value;
												if (v === '') delete rule.actions[g];
												else rule.actions[g] = v as PolicyAction;
												if (v === 'charge') ensurePricing();
											}}
										>
											<option value=""
												>{t('policies.defaultOpt', {
													action: ACTION_LABELS[draft.default_actions[g]]
												})}</option
											>
											{#each POLICY_ACTIONS.filter((a) => a !== 'charge' || chargeable(g)) as a (a)}<option
													value={a}
													>{ACTION_LABELS[a]}{a === 'charge'
														? t('policies.betaSuffix')
														: ''}</option
												>{/each}
										</select>
									</label>
								{/each}
							</div>
						</div>
					{/each}
					{#if adding}
						<div class="panel add-rule">
							<p class="muted" style="margin-bottom: 8px;">
								{t('policies.addHint')}
							</p>
							{#if uncoveredRoutes.length > 0}
								<table class="data" style="background: var(--bg-inset); margin-bottom: 12px;">
									<thead
										><tr
											><th>{t('policies.route')}</th><th>{t('policies.perDay')}</th><th
												><span class="sr-only">{t('policies.actions')}</span></th
											></tr
										></thead
									>
									<tbody>
										{#each uncoveredRoutes as r (r.pattern)}
											<tr>
												<td class="mono">{r.pattern}</td>
												<td class="mono">{fmtNum(r.requestsPerDay)}</td>
												<td style="text-align: right;">
													<button
														class="btn"
														onclick={() => {
															addPattern = r.pattern;
															addRoute();
														}}
														aria-label={t('policies.addRuleFor', { pattern: r.pattern })}
														>{t('policies.addRule')}</button
													>
												</td>
											</tr>
										{/each}
									</tbody>
								</table>
							{/if}
							<div style="display: flex; gap: 8px;">
								<input
									class="input mono"
									style="flex: 1;"
									placeholder="/custom/path/*"
									bind:value={addPattern}
									onkeydown={(e) => e.key === 'Enter' && addRoute()}
									aria-label={t('policies.customPattern')}
								/>
								<button class="btn" onclick={addRoute} disabled={!addPattern.trim()}
									>{t('policies.add')}</button
								>
								<button
									class="btn"
									onclick={() => {
										adding = false;
										addPattern = '';
									}}>{t('common.cancel')}</button
								>
							</div>
						</div>
					{:else}
						<button class="btn" onclick={() => (adding = true)}>{t('policies.addRouteRule')}</button
						>
					{/if}
				</div>
			{:else}
				<div class="panel" style="padding: var(--gutter); max-width: 560px;">
					<p class="muted" style="margin-bottom: 12px;">
						{t('policies.allowHint')}
					</p>
					<table class="data" style="background: var(--bg-inset); margin-bottom: 12px;">
						<thead
							><tr
								><th>{t('policies.kind')}</th><th>{t('policies.value')}</th><th
									><span class="sr-only">{t('policies.actions')}</span></th
								></tr
							></thead
						>
						<tbody>
							{#each draft.allowlist as entry, i (entry.kind + entry.value)}
								<tr>
									<td class="mono">{entry.kind}</td>
									<td class="mono">{entry.value}</td>
									<td style="text-align: right;">
										<button
											class="btn btn-danger"
											aria-label={t('policies.removeEntry', {
												kind: entry.kind,
												value: entry.value
											})}
											onclick={() => draft?.allowlist.splice(i, 1)}>{t('policies.remove')}</button
										>
									</td>
								</tr>
							{/each}
						</tbody>
					</table>
					<div style="display: flex; gap: 8px;">
						<select class="input" bind:value={newAllowKind} aria-label={t('policies.allowKind')}>
							<option value="ua">ua</option>
							<option value="ip">ip</option>
							<option value="asn">asn</option>
						</select>
						<input
							class="input mono"
							style="flex: 1;"
							placeholder="UptimeRobot/2.0"
							aria-label={t('policies.allowValue')}
							bind:value={newAllowValue}
						/>
						<button class="btn" onclick={addAllow}>{t('policies.add')}</button>
					</div>
				</div>
			{/if}
		</div>

		{#if changes.length > 0}
			<div class="diff panel-inset">
				<h2>{t('policies.pending')}</h2>
				<ul>
					{#each changes as line (line)}
						<li>{line}</li>
					{/each}
				</ul>
				<div class="diff-actions">
					<button class="btn" onclick={discard}>{t('policies.discard')}</button>
					<button class="btn btn-primary" onclick={save}
						>{t('policies.publish', { version: String(saved.version + 1) })}</button
					>
				</div>
			</div>
		{/if}
	{:else}
		<p class="muted" role="status">{t('policies.loading')}</p>
	{/if}
</div>

<style>
	.tabs-row {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
		margin-bottom: 20px;
	}
	.version {
		font-size: var(--text-xs);
	}
	.matrix-wrap {
		padding: 8px 10px 10px;
	}
	.matrix td:first-child {
		font-weight: 500;
	}
	.matrix th {
		text-align: center;
	}
	.mode-toggle {
		display: inline-flex;
		align-items: center;
		gap: 10px;
		height: var(--control-h);
		padding: 0 6px 0 14px;
		border: 1px solid var(--border-strong);
		border-radius: var(--radius-pill);
		font-size: var(--text-sm);
		font-weight: 500;
		background: var(--surface);
		cursor: pointer;
	}
	.mode-toggle.monitor {
		border-style: dashed;
	}
	.mode-text {
		min-width: 5ch;
	}
	.rules {
		display: flex;
		flex-direction: column;
		gap: var(--gutter);
		align-items: flex-start;
	}
	.rule {
		padding: 16px 20px 18px;
		width: 100%;
	}
	.rule-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		margin-bottom: 8px;
	}
	.pattern {
		font-size: var(--text-md);
	}
	.pattern-edit {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		flex: 1;
	}
	.pattern-edit input {
		max-width: 320px;
	}
	.add-rule {
		padding: 20px;
		width: 100%;
		max-width: 560px;
	}
	.rule-actions {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.mode-label {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		margin-right: 6px;
		font-size: var(--text-xs);
		font-weight: 500;
		cursor: pointer;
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
	.pricing {
		margin-top: var(--gutter);
		padding: var(--gutter);
		max-width: 640px;
	}
	.pricing h2 {
		margin-bottom: 8px;
	}
	.pricing p {
		font-size: var(--text-sm);
		margin-bottom: 12px;
	}
	.pricing-row {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
		gap: 12px;
	}
	.diff {
		margin-top: 20px;
		padding: 18px 22px;
		border-color: var(--accent-text);
		box-shadow: 0 0 0 3px var(--accent-tint);
		animation: fade-up var(--dur) var(--ease) both;
	}
	.diff h2 {
		margin-bottom: 8px;
	}
	.diff ul {
		list-style: none;
		margin: 0 0 12px;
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
	.diff-actions {
		display: flex;
		gap: 8px;
		justify-content: flex-end;
	}
	.plan-hint {
		margin-bottom: 16px;
	}
	.save-error {
		border-left-color: var(--block);
	}
</style>
