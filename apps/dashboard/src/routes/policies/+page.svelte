<script lang="ts">
	import { api } from '$lib/api';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { Action, AllowlistEntry, FamilyGroup, PolicyDoc } from '$lib/types';
	import { ACTIONS, FAMILY_GROUPS, GROUP_LABELS } from '$lib/types';
	import { diffPolicy } from '$lib/utils/diff';

	let saved: PolicyDoc | null = $state(null);
	let draft: PolicyDoc | null = $state(null);
	let volumes: Partial<Record<FamilyGroup, number>> = $state({});
	let tab: 'defaults' | 'routes' | 'allowlist' = $state('defaults');
	let savedNotice = $state('');

	$effect(() => {
		api.policy().then((p) => {
			saved = p;
			draft = structuredClone(p);
		});
		api.groupVolumes().then((v) => (volumes = v));
	});

	const changes = $derived(saved && draft ? diffPolicy(saved, draft, volumes) : []);

	function setDefault(group: FamilyGroup, action: Action) {
		if (draft) draft.default_actions[group] = action;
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
		const result = await api.savePolicy(next);
		saved = result;
		draft = structuredClone(result);
		savedNotice = `Policy v${result.version} published — SDKs pick it up within 60 s.`;
		setTimeout(() => (savedNotice = ''), 6000);
	}

	function discard() {
		if (saved) draft = structuredClone($state.snapshot(saved)) as PolicyDoc;
	}
</script>

<PageHeader title="Policies" showRange={false}>
	{#snippet action()}
		{#if draft}
			<label class="mode-toggle" class:monitor={draft.default_mode === 'monitor'}>
				<span class="mono">{draft.default_mode}</span>
				<input
					type="checkbox"
					checked={draft.default_mode === 'enforce'}
					onchange={(e) => {
						if (draft) draft.default_mode = e.currentTarget.checked ? 'enforce' : 'monitor';
					}}
					aria-label="Enforce site policy"
				/>
			</label>
		{/if}
	{/snippet}
</PageHeader>

<div class="content p-6">
	{#if savedNotice}
		<p class="panel" style="padding: 8px 12px; margin-bottom: 16px;" role="status">{savedNotice}</p>
	{/if}

	{#if draft && saved}
		<div class="tabs" role="tablist">
			{#each [['defaults', 'Site defaults'], ['routes', 'Route rules'], ['allowlist', 'Allowlist']] as [id, label] (id)}
				<button
					class="tab"
					role="tab"
					aria-selected={tab === id}
					class:active={tab === id}
					onclick={() => (tab = id as typeof tab)}>{label}</button
				>
			{/each}
			<span class="mono muted" style="margin-left: auto;"
				>policy v{saved.version} · {saved.site}</span
			>
		</div>

		{#if tab === 'defaults'}
			<div class="panel matrix-wrap" class:monitor={draft.default_mode === 'monitor'}>
				{#if draft.default_mode === 'monitor'}
					<p class="would-have" style="margin-bottom: 8px;">
						Monitor mode — actions below show what <strong>would have</strong> happened; nothing is blocked
						yet.
					</p>
				{/if}
				<table class="data" style="background: var(--bg-inset);">
					<thead>
						<tr>
							<th>Family group</th>
							{#each ACTIONS as a (a)}<th style="text-align: center;">{a}</th>{/each}
						</tr>
					</thead>
					<tbody>
						{#each FAMILY_GROUPS as g (g)}
							<tr>
								<td>{GROUP_LABELS[g]}</td>
								{#each ACTIONS as a (a)}
									<td style="text-align: center;">
										<input
											type="radio"
											name="default-{g}"
											value={a}
											checked={draft.default_actions[g] === a}
											onchange={() => setDefault(g, a)}
											aria-label={`${GROUP_LABELS[g]}: ${a}`}
										/>
									</td>
								{/each}
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{:else if tab === 'routes'}
			<div class="rules">
				{#each draft.routes as rule, i (rule.pattern)}
					<div class="rule panel" class:monitor={rule.mode === 'monitor'}>
						<div class="rule-head">
							<span class="mono pattern">{i + 1}. {rule.pattern}</span>
							<div class="rule-actions">
								<label class="mono mode-label">
									{rule.mode}
									{#if rule.mode === 'monitor'}<span class="would-have">(would have)</span>{/if}
									<input
										type="checkbox"
										checked={rule.mode === 'enforce'}
										onchange={(e) => (rule.mode = e.currentTarget.checked ? 'enforce' : 'monitor')}
										aria-label={`Enforce rule for ${rule.pattern}`}
									/>
								</label>
								<button
									class="btn"
									onclick={() => moveRoute(i, -1)}
									disabled={i === 0}
									aria-label="Move up">↑</button
								>
								<button
									class="btn"
									onclick={() => moveRoute(i, 1)}
									disabled={i === draft.routes.length - 1}
									aria-label="Move down">↓</button
								>
								<button class="btn btn-danger" onclick={() => removeRoute(i)}>Remove</button>
							</div>
						</div>
						<div class="overrides">
							{#each FAMILY_GROUPS as g (g)}
								<label class="override">
									<small>{GROUP_LABELS[g]}</small>
									<select
										class="input mono"
										value={rule.actions[g] ?? ''}
										onchange={(e) => {
											const v = e.currentTarget.value;
											if (v === '') delete rule.actions[g];
											else rule.actions[g] = v as Action;
										}}
									>
										<option value="">default ({draft.default_actions[g]})</option>
										{#each ACTIONS as a (a)}<option value={a}>{a}</option>{/each}
									</select>
								</label>
							{/each}
						</div>
					</div>
				{/each}
				<button
					class="btn"
					onclick={() =>
						draft && draft.routes.push({ pattern: '/new-route/*', mode: 'monitor', actions: {} })}
					>Add route rule</button
				>
			</div>
		{:else}
			<div class="panel" style="padding: var(--gutter); max-width: 560px;">
				<p class="muted" style="margin-bottom: 12px;">
					Allowlisted user agents, IPs and ASNs always bypass policy — use sparingly.
				</p>
				<table class="data" style="background: var(--bg-inset); margin-bottom: 12px;">
					<thead><tr><th>Kind</th><th>Value</th><th></th></tr></thead>
					<tbody>
						{#each draft.allowlist as entry, i (entry.kind + entry.value)}
							<tr>
								<td class="mono">{entry.kind}</td>
								<td class="mono">{entry.value}</td>
								<td style="text-align: right;">
									<button class="btn btn-danger" onclick={() => draft?.allowlist.splice(i, 1)}
										>Remove</button
									>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
				<div style="display: flex; gap: 8px;">
					<select class="input" bind:value={newAllowKind} aria-label="Allowlist kind">
						<option value="ua">ua</option>
						<option value="ip">ip</option>
						<option value="asn">asn</option>
					</select>
					<input
						class="input mono"
						style="flex: 1;"
						placeholder="UptimeRobot/2.0"
						bind:value={newAllowValue}
					/>
					<button class="btn" onclick={addAllow}>Add</button>
				</div>
			</div>
		{/if}

		{#if changes.length > 0}
			<div class="diff panel-inset">
				<h2>Pending changes</h2>
				<ul>
					{#each changes as line (line)}
						<li>{line}</li>
					{/each}
				</ul>
				<div class="diff-actions">
					<button class="btn" onclick={discard}>Discard</button>
					<button class="btn btn-primary" onclick={save}>Publish policy v{saved.version + 1}</button
					>
				</div>
			</div>
		{/if}
	{:else}
		<p class="muted">Loading policy…</p>
	{/if}
</div>

<style>
	.tabs {
		display: flex;
		align-items: center;
		gap: 4px;
		border-bottom: 1px solid var(--rule);
		margin-bottom: var(--gutter);
	}
	.tab {
		background: none;
		border: none;
		border-bottom: 2px solid transparent;
		padding: 6px 10px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		cursor: pointer;
	}
	.tab.active {
		color: var(--ink);
		border-bottom-color: var(--accent);
	}
	.matrix-wrap {
		padding: var(--gutter);
	}
	.mode-toggle {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		padding: 4px 10px;
		font-size: var(--text-sm);
		background: var(--bg-inset);
	}
	.rules {
		display: flex;
		flex-direction: column;
		gap: var(--gutter);
		align-items: flex-start;
	}
	.rule {
		padding: 12px var(--gutter);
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
	.rule-actions {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.mode-label {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-xs);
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
	.diff {
		margin-top: var(--gutter);
		padding: var(--gutter);
		border-color: var(--accent);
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
		border-bottom: 1px solid var(--rule);
	}
	.diff li:last-child {
		border-bottom: none;
	}
	.diff-actions {
		display: flex;
		gap: 8px;
		justify-content: flex-end;
	}
</style>
