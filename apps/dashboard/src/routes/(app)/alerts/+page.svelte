<script lang="ts">
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import Drawer from '$lib/components/Drawer.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import {
		EVENT_PAGE,
		addableKinds,
		alertsApi,
		deliveredLabel,
		destinationError,
		destinationName,
		parseThreshold,
		type KindSpec,
		type TestResult
	} from '$lib/api/alerts';
	import { errorText, hasControlPlane } from '$lib/api/request';
	import { atLeast, needs, teamApi } from '$lib/api/team';
	import type { AlertDestination, AlertEvent, AlertKind, AlertRule, Role } from '$lib/types';
	import { timeAgo } from '$lib/utils/format';

	let role = $state<Role>('member');
	const canEdit = $derived(atLeast(role, 'admin'));
	const editWhy = needs('admin', 'change alerts');

	let kinds: KindSpec[] = $state([]);
	let rules: AlertRule[] = $state([]);
	let destinations: AlertDestination[] = $state([]);
	let loadError = $state('');
	let ruleError = $state('');

	const specOf = (kind: AlertKind) => kinds.find((k) => k.kind === kind) ?? null;

	async function loadRules() {
		[rules, destinations] = await Promise.all([alertsApi.rules(), alertsApi.destinations()]);
	}

	$effect(() => {
		teamApi
			.me()
			.then((me) => (role = me.role))
			.catch(() => {});
		Promise.all([alertsApi.kinds().then((k) => (kinds = k)), loadRules(), loadEvents(true)]).catch(
			(e) => (loadError = errorText(e, 'Alerts could not be loaded.'))
		);
	});

	/* --- Rules ------------------------------------------------------------- */

	let drawerOpen = $state(false);
	let editing = $state<AlertRule | null>(null);
	let formKind: AlertKind = $state('spike');
	let formThreshold = $state('');
	let formDests: string[] = $state([]);
	let formEnabled = $state(true);
	let formError = $state('');
	let formBusy = $state(false);
	let deletingRule = $state<AlertRule | null>(null);

	const formSpec = $derived(specOf(editing?.kind ?? formKind));
	const creatable = $derived(addableKinds(kinds, rules));

	function openCreate() {
		editing = null;
		formKind = creatable[0]?.kind ?? 'spike';
		formThreshold = '';
		formDests = destinations.filter((d) => d.enabled).map((d) => d.id);
		formEnabled = true;
		formError = '';
		drawerOpen = true;
	}

	function openEdit(rule: AlertRule) {
		editing = rule;
		formThreshold = rule.thresholdValue === null ? '' : String(rule.thresholdValue);
		formDests = [...rule.destinations];
		formEnabled = rule.enabled;
		formError = '';
		drawerOpen = true;
	}

	async function saveRule() {
		const spec = formSpec;
		const parsed = parseThreshold(spec?.threshold ?? null, formThreshold);
		formError = parsed.error ?? '';
		if (formError) return;
		const system = spec?.system ?? false;
		formBusy = true;
		try {
			if (editing) {
				await alertsApi.updateRule(editing.id, {
					...(spec?.threshold ? { threshold: parsed.value } : {}),
					...(system ? {} : { destinations: formDests }),
					enabled: formEnabled
				});
			} else {
				await alertsApi.createRule({
					kind: formKind,
					threshold: parsed.value,
					destinations: system ? [] : formDests,
					enabled: formEnabled
				});
			}
			drawerOpen = false;
			await loadRules();
		} catch (e) {
			formError = errorText(e, 'Could not save the rule.');
		} finally {
			formBusy = false;
		}
	}

	async function toggleRule(rule: AlertRule, enabled: boolean) {
		ruleError = '';
		try {
			await alertsApi.updateRule(rule.id, { enabled });
		} catch (e) {
			ruleError = errorText(e, 'Could not change the rule.');
		}
		await loadRules().catch(() => {});
	}

	async function deleteRule() {
		const rule = deletingRule;
		deletingRule = null;
		if (!rule) return;
		ruleError = '';
		try {
			await alertsApi.deleteRule(rule.id);
			await loadRules();
			await loadEvents(true);
		} catch (e) {
			ruleError = errorText(e, 'Could not delete the rule.');
		}
	}

	function deliversTo(rule: AlertRule): string {
		if (rule.system) return 'organization owner (email)';
		const names = rule.destinations
			.map((id) => destinations.find((d) => d.id === id))
			.filter((d): d is AlertDestination => !!d)
			.map((d) => (d.enabled ? destinationName(d) : `${destinationName(d)} (off)`));
		if (rule.apiDestinations) names.push(`${rule.apiDestinations} set via API`);
		return names.length ? names.join(', ') : 'nowhere yet';
	}

	/* --- Destinations --------------------------------------------------------- */

	let destKind: 'email' | 'slack' = $state('email');
	let destTarget = $state('');
	let destLabel = $state('');
	let destError = $state('');
	let destBusy = $state(false);
	let removingDest = $state<AlertDestination | null>(null);
	let testing: string | null = $state(null);
	let testResults: Record<string, { ok: boolean; text: string }> = $state({});

	async function addDestination() {
		destError = destinationError(destKind, destTarget) ?? '';
		if (destError) return;
		destBusy = true;
		try {
			await alertsApi.createDestination(destKind, destTarget, destLabel.trim() || null);
			destTarget = '';
			destLabel = '';
			await loadRules();
		} catch (e) {
			destError = errorText(e, 'Could not add the destination.');
		} finally {
			destBusy = false;
		}
	}

	async function toggleDest(d: AlertDestination, enabled: boolean) {
		destError = '';
		try {
			await alertsApi.updateDestination(d.id, { enabled });
		} catch (e) {
			destError = errorText(e, 'Could not change the destination.');
		}
		await loadRules().catch(() => {});
	}

	async function removeDestination() {
		const d = removingDest;
		removingDest = null;
		if (!d) return;
		try {
			await alertsApi.deleteDestination(d.id);
			await loadRules();
		} catch (e) {
			destError = errorText(e, 'Could not remove the destination.');
		}
	}

	async function sendTest(d: AlertDestination) {
		testing = d.id;
		try {
			const r: TestResult = await alertsApi.testDestination(d.id);
			testResults = { ...testResults, [d.id]: { ok: true, text: r.note } };
		} catch (e) {
			testResults = {
				...testResults,
				[d.id]: { ok: false, text: errorText(e, 'The test alert failed.') }
			};
		} finally {
			testing = null;
		}
	}

	const testLabel = (d: AlertDestination) =>
		d.kind === 'slack' ? 'Send test (posts to Slack)' : 'Send test (console)';

	/* --- Events ----------------------------------------------------------------- */

	let events: AlertEvent[] = $state([]);
	let evKind: AlertKind | '' = $state('');
	let evDays: number | undefined = $state(undefined);
	let evUndelivered = $state(false);
	let evMore = $state(false);
	let evBusy = $state(false);
	let evError = $state('');

	async function loadEvents(reset: boolean) {
		evBusy = true;
		evError = '';
		try {
			const before = reset ? undefined : events[events.length - 1]?.ts;
			const page = await alertsApi.events({
				kind: evKind,
				days: evDays,
				undelivered: evUndelivered,
				before,
				limit: EVENT_PAGE
			});
			events = reset ? page : [...events, ...page];
			evMore = page.length === EVENT_PAGE;
		} catch (e) {
			evError = errorText(e, 'The alert history could not be loaded.');
		} finally {
			evBusy = false;
		}
	}

	const ruleLabel = (id: string | null) => rules.find((r) => r.id === id)?.label ?? null;
</script>

<PageHeader title="Alerts" showRange={false}>
	{#snippet action()}
		<button
			class="btn btn-primary"
			disabled={!canEdit || creatable.length === 0}
			title={canEdit ? undefined : editWhy}
			onclick={openCreate}>Add rule</button
		>
	{/snippet}
</PageHeader>

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	{#if loadError}<p class="col-span-12 error panel banner" role="alert">{loadError}</p>{/if}
	{#if !canEdit}
		<p class="col-span-12 muted">{editWhy} You can read rules, destinations and history.</p>
	{/if}

	<section class="col-span-12 panel section" aria-labelledby="alerts-rules">
		<h2 id="alerts-rules">Rules</h2>
		<div class="panel-inset">
			<table class="data">
				<thead
					><tr><th>Rule</th><th>Fires when</th><th>Delivers to</th><th>On</th><th></th></tr></thead
				>
				<tbody>
					{#each rules as r (r.id)}
						<tr class:off={!r.enabled}>
							<td>
								{r.label}
								{#if r.system}<span class="tag mono" title="Runs as its own scan, once per site"
										>system</span
									>{/if}
							</td>
							<td class="wrap-cell">{r.threshold}</td>
							<td class="wrap-cell muted-cell">{deliversTo(r)}</td>
							<td>
								<input
									type="checkbox"
									checked={r.enabled}
									disabled={!canEdit}
									title={canEdit ? undefined : editWhy}
									aria-label={`${r.enabled ? 'Pause' : 'Enable'} ${r.label}`}
									onchange={(e) => toggleRule(r, e.currentTarget.checked)}
								/>
							</td>
							<td class="actions-cell">
								<button class="btn" disabled={!canEdit} onclick={() => openEdit(r)}>Edit</button>
								{#if !r.system}
									<button
										class="btn btn-danger"
										disabled={!canEdit}
										onclick={() => (deletingRule = r)}>Delete</button
									>
								{/if}
							</td>
						</tr>
					{:else}
						<tr><td colspan="5" class="muted">No rules yet.</td></tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if deletingRule}
			<div class="gap">
				<ConfirmLine
					summary={`Delete "${deletingRule.label}" — it stops firing and its alert history is removed.`}
					confirmLabel="Delete rule"
					danger
					onconfirm={deleteRule}
					oncancel={() => (deletingRule = null)}
				/>
			</div>
		{/if}
		{#if ruleError}<p class="error small" role="alert">{ruleError}</p>{/if}
		<p class="muted small gap">
			System alerts run as their own scans and always email the organization owner; pause them here.
			The other rules are checked by the daily job and go to the destinations you pick.
		</p>
	</section>

	<section class="col-span-12 panel section" aria-labelledby="alerts-destinations">
		<h2 id="alerts-destinations">Destinations</h2>
		<div class="panel-inset">
			<table class="data">
				<thead
					><tr><th>Kind</th><th>Target</th><th>Label</th><th>Rules</th><th>On</th><th></th></tr
					></thead
				>
				<tbody>
					{#each destinations as d (d.id)}
						<tr class:off={!d.enabled}>
							<td class="mono">{d.kind}</td>
							<td class="mono">{d.target}</td>
							<td>{d.label ?? '—'}</td>
							<td class="num">{d.rules}</td>
							<td>
								<input
									type="checkbox"
									checked={d.enabled}
									disabled={!canEdit}
									aria-label={`Enable ${destinationName(d)}`}
									onchange={(e) => toggleDest(d, e.currentTarget.checked)}
								/>
							</td>
							<td class="actions-cell">
								<button
									class="btn"
									disabled={!canEdit || testing === d.id}
									title={canEdit ? undefined : editWhy}
									onclick={() => sendTest(d)}>{testing === d.id ? 'Sending…' : testLabel(d)}</button
								>
								<button
									class="btn btn-danger"
									disabled={!canEdit}
									onclick={() => (removingDest = d)}>Remove</button
								>
							</td>
						</tr>
						{#if testResults[d.id]}
							<tr class="result">
								<td colspan="6" class:error={!testResults[d.id].ok} class="small"
									>{testResults[d.id].ok ? 'Test sent: ' : ''}{testResults[d.id].text}</td
								>
							</tr>
						{/if}
					{:else}
						<tr
							><td colspan="6" class="muted"
								>No destinations yet — add an email or Slack webhook.</td
							></tr
						>
					{/each}
				</tbody>
			</table>
		</div>
		{#if removingDest}
			<div class="gap">
				<ConfirmLine
					summary={`Remove ${destinationName(removingDest)} — ${removingDest.rules} rule(s) stop delivering there.`}
					confirmLabel="Remove destination"
					danger
					onconfirm={removeDestination}
					oncancel={() => (removingDest = null)}
				/>
			</div>
		{/if}

		<form
			class="row gap"
			onsubmit={(e) => {
				e.preventDefault();
				addDestination();
			}}
		>
			<select class="input" aria-label="Destination kind" bind:value={destKind} disabled={!canEdit}>
				<option value="email">Email</option>
				<option value="slack">Slack webhook</option>
			</select>
			<input
				class="input grow mono"
				aria-label="Destination target"
				placeholder={destKind === 'email'
					? 'oncall@company.com'
					: 'https://hooks.slack.com/services/T…/B…/…'}
				bind:value={destTarget}
				disabled={!canEdit}
			/>
			<input
				class="input label-input"
				aria-label="Destination label"
				placeholder={destKind === 'slack' ? '#channel (optional)' : 'label (optional)'}
				maxlength="80"
				bind:value={destLabel}
				disabled={!canEdit}
			/>
			<button class="btn btn-primary" disabled={!canEdit || destBusy}>Add destination</button>
		</form>
		{#if destError}<p class="error small" role="alert">{destError}</p>{/if}
		<p class="muted small">
			{#if !hasControlPlane()}
				Demo mode: nothing is stored or sent.
			{:else if destKind === 'email'}
				Email sending is off on this deployment: alert and test emails are written to the
				control-plane log instead of being sent.
			{:else}
				Slack webhook URLs are secrets: only a hint is shown after saving. "Send test" makes a real
				POST to the URL you entered, so a message appears in that Slack channel.
			{/if}
		</p>
	</section>

	<section class="col-span-12 panel section">
		<div class="head">
			<h2>Alert history</h2>
			<div class="row tight">
				<select
					class="input"
					aria-label="Filter by kind"
					bind:value={evKind}
					onchange={() => loadEvents(true)}
				>
					<option value="">All kinds</option>
					{#each kinds as k (k.kind)}<option value={k.kind}>{k.label}</option>{/each}
				</select>
				<select
					class="input"
					aria-label="Filter by period"
					bind:value={evDays}
					onchange={() => loadEvents(true)}
				>
					<option value={undefined}>All time</option>
					<option value={1}>Last 24 h</option>
					<option value={7}>Last 7 days</option>
					<option value={30}>Last 30 days</option>
				</select>
				<label class="check muted">
					<input type="checkbox" bind:checked={evUndelivered} onchange={() => loadEvents(true)} />
					Not delivered only
				</label>
			</div>
		</div>
		{#if evError}<p class="error small" role="alert">{evError}</p>{/if}
		{#if events.length === 0 && !evBusy}
			<p class="muted">No alerts match — that's a quiet fence.</p>
		{:else}
			<div class="panel-inset">
				<table class="data">
					<thead
						><tr><th>When</th><th>Kind</th><th>Rule</th><th>Message</th><th>Delivered to</th></tr
						></thead
					>
					<tbody>
						{#each events as e (e.id)}
							<tr>
								<td class="mono" title={e.ts}>{timeAgo(e.ts)}</td>
								<td class="mono">{e.kind.replaceAll('_', ' ')}</td>
								<td class="muted-cell">{ruleLabel(e.ruleId) ?? '—'}</td>
								<td class="wrap-cell">{e.message}</td>
								<td class="mono wrap-cell">
									{e.delivered.length
										? e.delivered.map(deliveredLabel).join(', ')
										: 'not delivered'}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if evMore}
				<button class="btn gap" disabled={evBusy} onclick={() => loadEvents(false)}
					>Load older</button
				>
			{/if}
		{/if}
	</section>
</div>

<Drawer bind:open={drawerOpen} title={editing ? `Edit: ${editing.label}` : 'Add alert rule'}>
	<form
		class="form"
		onsubmit={(e) => {
			e.preventDefault();
			saveRule();
		}}
	>
		{#if !editing}
			<label class="field">
				<small>Kind</small>
				<select class="input" bind:value={formKind}>
					{#each creatable as k (k.kind)}<option value={k.kind}
							>{k.label}{k.system ? ' (system)' : ''}</option
						>{/each}
				</select>
			</label>
		{/if}
		{#if formSpec}
			<p class="small">Fires when {formSpec.description}.</p>
			<p class="muted small">{formSpec.schedule}; delivered to {formSpec.delivery}.</p>
			{#if formSpec.threshold}
				{@const t = formSpec.threshold}
				<label class="field">
					<small>{t.label} ({t.unit})</small>
					<input
						class="input mono"
						inputmode="decimal"
						placeholder={`default ${t.default}`}
						bind:value={formThreshold}
					/>
					<span class="muted small"
						>{t.min}–{t.max}; leave empty for the default ({t.default}).</span
					>
				</label>
			{:else}
				<p class="muted small">No adjustable threshold for this alert.</p>
			{/if}
			{#if !formSpec.system}
				<fieldset class="field">
					<small>Deliver to</small>
					{#each destinations as d (d.id)}
						<label class="check">
							<input type="checkbox" value={d.id} bind:group={formDests} />
							{destinationName(d)}{d.enabled ? '' : ' (off)'}
						</label>
					{:else}
						<span class="muted small"
							>No destinations yet — add one on the Alerts screen first.</span
						>
					{/each}
				</fieldset>
			{/if}
		{/if}
		<label class="check">
			<input type="checkbox" bind:checked={formEnabled} />
			Enabled
		</label>
		{#if formError}<p class="error small" role="alert">{formError}</p>{/if}
		<div class="row">
			<button class="btn btn-primary" disabled={formBusy}>{editing ? 'Save' : 'Add rule'}</button>
			<button type="button" class="btn" onclick={() => (drawerOpen = false)}>Cancel</button>
		</div>
	</form>
</Drawer>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
	.head {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
		gap: var(--gutter);
	}
	.row {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.row.tight {
		gap: 6px;
	}
	.grow {
		flex: 1;
		min-width: 0;
	}
	.label-input {
		width: 200px;
	}
	.gap {
		margin-top: 8px;
	}
	.banner {
		padding: 8px 12px;
	}
	.tag {
		margin-left: 6px;
		font-size: var(--text-xs);
		padding: 0 5px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
	tr.off td {
		color: var(--ink-2);
	}
	.wrap-cell {
		white-space: normal;
	}
	.muted-cell {
		color: var(--ink-2);
	}
	.actions-cell {
		text-align: right;
		width: 1%;
		white-space: nowrap;
	}
	.actions-cell .btn + .btn {
		margin-left: 6px;
	}
	tr.result td {
		height: auto;
		padding: 6px 12px;
		color: var(--ink-2);
	}
	tr.result td.error {
		color: var(--block);
	}
	.form {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 4px;
		border: none;
		padding: 0;
		margin: 0;
	}
	.check {
		display: flex;
		gap: 6px;
		align-items: center;
		font-size: var(--text-sm);
	}
	.small {
		font-size: var(--text-xs);
	}
	.error {
		color: var(--block);
	}
</style>
