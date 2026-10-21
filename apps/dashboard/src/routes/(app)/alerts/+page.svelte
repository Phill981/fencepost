<script lang="ts">
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import Drawer from '$lib/components/Drawer.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import {
		EVENT_PAGE,
		OWNER,
		addableKinds,
		alertsApi,
		deliveredLabel,
		deliveryOutcome,
		deliveryState,
		destinationError,
		destinationName,
		parseThreshold,
		testLabel,
		type KindSpec,
		type TestResult
	} from '$lib/api/alerts';
	import { errorText, hasControlPlane } from '$lib/api/request';
	import { atLeast, needs, teamApi } from '$lib/api/team';
	import type {
		AlertDestination,
		AlertEvent,
		AlertKind,
		AlertRule,
		DestinationKind,
		Role,
		WebhookDelivery
	} from '$lib/types';
	import { fmtDateTime, timeAgo } from '$lib/utils/format';
	import { t } from '$lib/i18n';
	import UpgradeHint from '$lib/components/UpgradeHint.svelte';

	let role = $state<Role>('member');
	const canEdit = $derived(atLeast(role, 'admin'));
	const editWhy = needs('admin', 'changeAlerts');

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
			(e) => (loadError = errorText(e, t('alerts.loadFailed')))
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
		formDests = [OWNER, ...destinations.filter((d) => d.enabled).map((d) => d.id)];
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
		const dests = system ? formDests : formDests.filter((id) => id !== OWNER);
		if (system && dests.length === 0) {
			formError = t('alerts.pickOne');
			return;
		}
		formBusy = true;
		try {
			if (editing) {
				await alertsApi.updateRule(editing.id, {
					...(spec?.threshold ? { threshold: parsed.value } : {}),
					destinations: dests,
					enabled: formEnabled
				});
			} else {
				await alertsApi.createRule({
					kind: formKind,
					threshold: parsed.value,
					destinations: dests,
					enabled: formEnabled
				});
			}
			drawerOpen = false;
			await loadRules();
		} catch (e) {
			formError = errorText(e, t('alerts.saveFailed'));
		} finally {
			formBusy = false;
		}
	}

	async function toggleRule(rule: AlertRule, enabled: boolean) {
		ruleError = '';
		try {
			await alertsApi.updateRule(rule.id, { enabled });
		} catch (e) {
			ruleError = errorText(e, t('alerts.changeFailed'));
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
			ruleError = errorText(e, t('alerts.deleteFailed'));
		}
	}

	function deliversTo(rule: AlertRule): string {
		const names = rule.destinations.flatMap((id) => {
			if (id === OWNER) return rule.system ? [t('alerts.owner')] : [];
			const d = destinations.find((x) => x.id === id);
			if (!d) return [];
			return [d.enabled ? destinationName(d) : t('alerts.off', { name: destinationName(d) })];
		});
		if (rule.apiDestinations) names.push(t('alerts.viaApi', { n: rule.apiDestinations }));
		return names.length ? names.join(', ') : t('alerts.nowhere');
	}

	/* --- Destinations --------------------------------------------------------- */

	let destKind: DestinationKind = $state('email');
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
			const created = await alertsApi.createDestination(
				destKind,
				destTarget,
				destLabel.trim() || null
			);
			if (created.secret)
				secretShown = { name: destinationName(created), secret: created.secret, until: null };
			destTarget = '';
			destLabel = '';
			await loadRules();
		} catch (e) {
			destError = errorText(e, t('alerts.addDestFailed'));
		} finally {
			destBusy = false;
		}
	}

	async function toggleDest(d: AlertDestination, enabled: boolean) {
		destError = '';
		try {
			await alertsApi.updateDestination(d.id, { enabled });
		} catch (e) {
			destError = errorText(e, t('alerts.changeDestFailed'));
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
			destError = errorText(e, t('alerts.removeDestFailed'));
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
				[d.id]: { ok: false, text: errorText(e, t('alerts.testFailed')) }
			};
		} finally {
			testing = null;
		}
		if (logOpen === d.id) await loadLog(d.id);
	}

	/* --- Webhooks: secret shown once, rotation, delivery log ------------------ */

	let secretShown = $state<{ name: string; secret: string; until: string | null } | null>(null);
	let copied = $state(false);
	let rotating = $state<AlertDestination | null>(null);
	let logOpen: string | null = $state(null);
	let logs: Record<string, WebhookDelivery[]> = $state({});
	let logError = $state('');

	async function rotateSecret() {
		const d = rotating;
		rotating = null;
		if (!d) return;
		destError = '';
		try {
			const r = await alertsApi.rotateSecret(d.id);
			copied = false;
			secretShown = { name: destinationName(d), secret: r.secret, until: r.previousValidUntil };
			await loadRules();
		} catch (e) {
			destError = errorText(e, t('alerts.rotateFailed'));
		}
	}

	async function copySecret() {
		if (!secretShown) return;
		try {
			await navigator.clipboard.writeText(secretShown.secret);
			copied = true;
		} catch {
			copied = false;
		}
	}

	async function loadLog(id: string) {
		logError = '';
		try {
			logs = { ...logs, [id]: await alertsApi.deliveries(id) };
		} catch (e) {
			logError = errorText(e, t('alerts.logFailed'));
		}
	}

	async function toggleLog(d: AlertDestination) {
		if (logOpen === d.id) {
			logOpen = null;
			return;
		}
		logOpen = d.id;
		await loadLog(d.id);
	}

	const kindName = (kind: DestinationKind) =>
		kind === 'slack' ? 'Slack' : kind === 'webhook' ? 'Webhook' : t('alerts.email');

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
			evError = errorText(e, t('alerts.historyFailed'));
		} finally {
			evBusy = false;
		}
	}

	const ruleLabel = (id: string | null) => rules.find((r) => r.id === id)?.label ?? null;
</script>

<PageHeader title={t('alerts.title')} showRange={false}>
	{#snippet action()}
		<button
			class="btn btn-primary"
			disabled={!canEdit || creatable.length === 0}
			title={canEdit ? undefined : editWhy}
			onclick={openCreate}>{t('alerts.addRule')}</button
		>
	{/snippet}
</PageHeader>

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	<div class="col-span-12"><UpgradeHint feature="alerts" compact /></div>
	{#if loadError}<p class="col-span-12 error panel banner" role="alert">{loadError}</p>{/if}
	{#if !canEdit}
		<p class="col-span-12 muted">{editWhy} {t('alerts.readOnly')}</p>
	{/if}

	<section class="col-span-12 panel section" aria-labelledby="alerts-rules" data-tour="alert-rules">
		<h2 id="alerts-rules">{t('alerts.rules')}</h2>
		<div class="panel-inset">
			<table class="data">
				<thead
					><tr
						><th>{t('alerts.rule')}</th><th>{t('alerts.firesWhen')}</th><th
							>{t('alerts.deliversTo')}</th
						><th>{t('alerts.on')}</th><th><span class="sr-only">{t('alerts.actions')}</span></th
						></tr
					></thead
				>
				<tbody>
					{#each rules as r (r.id)}
						<tr class:off={!r.enabled}>
							<td>
								{r.label}
								{#if r.system}<span class="tag" title={t('alerts.systemTitle')}
										>{t('alerts.system')}</span
									>{/if}
							</td>
							<td class="wrap-cell">{r.threshold}</td>
							<td class="wrap-cell muted-cell">{deliversTo(r)}</td>
							<td>
								<input
									type="checkbox"
									class="switch"
									checked={r.enabled}
									disabled={!canEdit}
									title={canEdit ? undefined : editWhy}
									aria-label={r.enabled
										? t('alerts.pause', { label: r.label })
										: t('alerts.enable', { label: r.label })}
									onchange={(e) => toggleRule(r, e.currentTarget.checked)}
								/>
							</td>
							<td class="actions-cell">
								<button class="btn" disabled={!canEdit} onclick={() => openEdit(r)}
									>{t('alerts.edit')}</button
								>
								{#if !r.system}
									<button
										class="btn btn-danger"
										disabled={!canEdit}
										onclick={() => (deletingRule = r)}>{t('alerts.delete')}</button
									>
								{/if}
							</td>
						</tr>
					{:else}
						<tr><td colspan="5" class="muted">{t('alerts.noRules')}</td></tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if deletingRule}
			<div class="gap">
				<ConfirmLine
					summary={t('alerts.deleteSummary', { label: deletingRule.label })}
					confirmLabel={t('alerts.deleteRule')}
					danger
					onconfirm={deleteRule}
					oncancel={() => (deletingRule = null)}
				/>
			</div>
		{/if}
		{#if ruleError}<p class="error small" role="alert">{ruleError}</p>{/if}
		<p class="muted small gap">
			{t('alerts.systemNote')}
		</p>
	</section>

	<section class="col-span-12 panel section" aria-labelledby="alerts-destinations">
		<h2 id="alerts-destinations">{t('alerts.destinations')}</h2>
		<div class="panel-inset">
			<table class="data">
				<thead
					><tr
						><th>{t('alerts.kind')}</th><th>{t('alerts.target')}</th><th>{t('alerts.label')}</th><th
							>{t('alerts.rules')}</th
						><th>{t('alerts.on')}</th><th><span class="sr-only">{t('alerts.actions')}</span></th
						></tr
					></thead
				>
				<tbody>
					{#each destinations as d (d.id)}
						<tr class:off={!d.enabled}>
							<td class="mono">{kindName(d.kind)}</td>
							<td class="mono wrap-cell break">{d.target}</td>
							<td>{d.label ?? '—'}</td>
							<td class="num">{d.rules}</td>
							<td>
								<input
									type="checkbox"
									class="switch"
									checked={d.enabled}
									disabled={!canEdit}
									aria-label={t('alerts.enableDest', { name: destinationName(d) })}
									onchange={(e) => toggleDest(d, e.currentTarget.checked)}
								/>
							</td>
							<td class="actions-cell">
								<button
									class="btn"
									disabled={!canEdit || testing === d.id}
									title={canEdit ? undefined : editWhy}
									onclick={() => sendTest(d)}
									>{testing === d.id ? t('alerts.sending') : testLabel(d.kind)}</button
								>
								{#if d.kind === 'webhook'}
									<button
										class="btn"
										aria-expanded={logOpen === d.id}
										aria-controls={`log-${d.id}`}
										onclick={() => toggleLog(d)}
										>{logOpen === d.id ? t('alerts.hideLog') : t('alerts.showLog')}</button
									>
									<button
										class="btn"
										disabled={!canEdit}
										title={canEdit ? undefined : editWhy}
										onclick={() => (rotating = d)}>{t('alerts.rotate')}</button
									>
								{/if}
								<button
									class="btn btn-danger"
									disabled={!canEdit}
									onclick={() => (removingDest = d)}>{t('alerts.remove')}</button
								>
							</td>
						</tr>
						{#if testResults[d.id]}
							<tr class="result">
								<td
									colspan="6"
									class:error={!testResults[d.id].ok}
									class="small"
									role={testResults[d.id].ok ? 'status' : 'alert'}
									>{testResults[d.id].ok
										? t('alerts.testSent', { text: testResults[d.id].text })
										: testResults[d.id].text}</td
								>
							</tr>
						{/if}
						{#if logOpen === d.id}
							<tr class="log-row">
								<td colspan="6" id={`log-${d.id}`}>
									<p class="small strong">{t('alerts.logTitle', { name: destinationName(d) })}</p>
									<p class="muted small">{t('alerts.logHint')}</p>
									{#if logError}
										<p class="error small" role="alert">{logError}</p>
									{:else if !logs[d.id]?.length}
										<p class="muted small">{t('alerts.logEmpty')}</p>
									{:else}
										<table
											class="data log"
											aria-label={t('alerts.logTitle', { name: destinationName(d) })}
										>
											<thead
												><tr
													><th>{t('alerts.when')}</th><th>{t('alerts.log.event')}</th><th
														>{t('alerts.log.attempt')}</th
													><th>{t('alerts.log.result')}</th><th>{t('alerts.log.state')}</th><th
														>{t('alerts.log.duration')}</th
													></tr
												></thead
											>
											<tbody>
												{#each logs[d.id] as e (e.id)}
													<tr
														class:failed={e.state === 'failed' || (e.attempt > 0 && !e.ok)}
														data-state={e.state}
													>
														<td class="mono" title={fmtDateTime(e.at)}>{timeAgo(e.at)}</td>
														<td class="mono">{e.eventType}</td>
														<td class="num">{e.attempt || '—'}</td>
														<td class="mono" title={e.error ?? undefined}>{deliveryOutcome(e)}</td>
														<td class="state">{deliveryState(e)}</td>
														<td class="num"
															>{e.attempt ? t('alerts.log.ms', { n: e.durationMs }) : '—'}</td
														>
													</tr>
												{/each}
											</tbody>
										</table>
									{/if}
								</td>
							</tr>
						{/if}
					{:else}
						<tr><td colspan="6" class="muted">{t('alerts.noDests')}</td></tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if rotating}
			<div class="gap">
				<ConfirmLine
					summary={t('alerts.rotateSummary', { name: destinationName(rotating) })}
					confirmLabel={t('alerts.rotate')}
					onconfirm={rotateSecret}
					oncancel={() => (rotating = null)}
				/>
			</div>
		{/if}
		{#if secretShown}
			<div class="secret panel-inset gap" role="region" aria-labelledby="secret-title">
				<p class="small strong" id="secret-title">
					{t('alerts.secretTitle', { name: secretShown.name })}
				</p>
				<div class="row">
					<code class="mono grow break" data-testid="webhook-secret">{secretShown.secret}</code>
					<button type="button" class="btn" onclick={copySecret}
						>{copied ? t('alerts.copied') : t('alerts.copy')}</button
					>
					<button
						type="button"
						class="btn"
						onclick={() => {
							secretShown = null;
							copied = false;
						}}>{t('alerts.done')}</button
					>
				</div>
				<p class="muted small">{t('alerts.secretOnce')}</p>
				{#if secretShown.until}
					<p class="muted small">
						{t('alerts.secretPrevious', { until: fmtDateTime(secretShown.until) })}
					</p>
				{/if}
			</div>
		{/if}
		{#if removingDest}
			<div class="gap">
				<ConfirmLine
					summary={t('alerts.removeSummary', {
						name: destinationName(removingDest),
						count: removingDest.rules
					})}
					confirmLabel={t('alerts.removeDest')}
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
			<select
				class="input"
				aria-label={t('alerts.destKind')}
				bind:value={destKind}
				disabled={!canEdit}
			>
				<option value="email">{t('alerts.email')}</option>
				<option value="slack">{t('alerts.slack')}</option>
				<option value="webhook">{t('alerts.webhook')}</option>
			</select>
			<input
				class="input grow mono"
				aria-label={t('alerts.destTarget')}
				placeholder={destKind === 'email'
					? 'oncall@company.com'
					: destKind === 'webhook'
						? 'https://hooks.example.com/fencepost'
						: 'https://hooks.slack.com/services/T…/B…/…'}
				bind:value={destTarget}
				disabled={!canEdit}
			/>
			<input
				class="input label-input"
				aria-label={t('alerts.destLabel')}
				placeholder={destKind === 'slack' ? t('alerts.channelOptional') : t('alerts.labelOptional')}
				maxlength="80"
				bind:value={destLabel}
				disabled={!canEdit}
			/>
			<button class="btn btn-primary" disabled={!canEdit || destBusy}>{t('alerts.addDest')}</button>
		</form>
		{#if destError}<p class="error small" role="alert">{destError}</p>{/if}
		<p class="muted small">
			{#if !hasControlPlane()}
				{t('alerts.demo')}
			{:else if destKind === 'email'}
				{t('alerts.emailOff')}
			{:else if destKind === 'webhook'}
				{t('alerts.webhookNote')}
			{:else}
				{t('alerts.slackSecret')}
			{/if}
		</p>
	</section>

	<section class="col-span-12 panel section">
		<div class="head">
			<h2 id="alerts-history">{t('alerts.history')}</h2>
			<div class="row tight" role="group" aria-label={t('alerts.historyFilters')}>
				<select
					class="input"
					aria-label={t('alerts.filterKind')}
					bind:value={evKind}
					onchange={() => loadEvents(true)}
				>
					<option value="">{t('alerts.allKinds')}</option>
					{#each kinds as k (k.kind)}<option value={k.kind}>{k.label}</option>{/each}
				</select>
				<select
					class="input"
					aria-label={t('alerts.filterPeriod')}
					bind:value={evDays}
					onchange={() => loadEvents(true)}
				>
					<option value={undefined}>{t('alerts.allTime')}</option>
					<option value={1}>{t('alerts.last24')}</option>
					<option value={7}>{t('alerts.last7')}</option>
					<option value={30}>{t('alerts.last30')}</option>
				</select>
				<label class="check muted">
					<input type="checkbox" bind:checked={evUndelivered} onchange={() => loadEvents(true)} />
					{t('alerts.undeliveredOnly')}
				</label>
			</div>
		</div>
		{#if evError}<p class="error small" role="alert">{evError}</p>{/if}
		{#if events.length === 0 && !evBusy}
			<p class="muted">{t('alerts.quiet')}</p>
		{:else}
			<div class="panel-inset">
				<table class="data">
					<thead
						><tr
							><th>{t('alerts.when')}</th><th>{t('alerts.kind')}</th><th>{t('alerts.rule')}</th><th
								>{t('alerts.message')}</th
							><th>{t('alerts.deliveredTo')}</th></tr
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
										: t('alerts.notDelivered')}
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if evMore}
				<button class="btn gap" disabled={evBusy} onclick={() => loadEvents(false)}
					>{t('alerts.loadOlder')}</button
				>
			{/if}
		{/if}
	</section>
</div>

<Drawer
	bind:open={drawerOpen}
	title={editing ? t('alerts.editTitle', { label: editing.label }) : t('alerts.addTitle')}
>
	<form
		class="form"
		onsubmit={(e) => {
			e.preventDefault();
			saveRule();
		}}
	>
		{#if !editing}
			<label class="field">
				<small>{t('alerts.kind')}</small>
				<select class="input" bind:value={formKind}>
					{#each creatable as k (k.kind)}<option value={k.kind}
							>{k.label}{k.system ? t('alerts.systemSuffix') : ''}</option
						>{/each}
				</select>
			</label>
		{/if}
		{#if formSpec}
			<p class="small">{t('alerts.firesWhenLine', { description: formSpec.description })}</p>
			<p class="muted small">
				{t('alerts.scheduleLine', { schedule: formSpec.schedule, delivery: formSpec.delivery })}
			</p>
			{#if formSpec.threshold}
				{@const th = formSpec.threshold}
				<label class="field">
					<small>{th.label} ({th.unit})</small>
					<input
						class="input mono"
						inputmode="decimal"
						placeholder={t('alerts.defaultN', { n: th.default })}
						aria-describedby="threshold-hint"
						bind:value={formThreshold}
					/>
					<span class="muted small" id="threshold-hint"
						>{t('alerts.range', { min: th.min, max: th.max, default: th.default })}</span
					>
				</label>
			{:else}
				<p class="muted small">{t('alerts.noAdjustable')}</p>
			{/if}
			<fieldset class="field">
				<legend class="legend-small">{t('alerts.deliverTo')}</legend>
				{#if formSpec.system}
					<label class="check">
						<input type="checkbox" value={OWNER} bind:group={formDests} />
						{t('alerts.owner')}
					</label>
				{/if}
				{#each destinations as d (d.id)}
					<label class="check">
						<input type="checkbox" value={d.id} bind:group={formDests} />
						{destinationName(d)}{d.enabled ? '' : t('alerts.offSuffix')}
					</label>
				{:else}
					{#if !formSpec.system}<span class="muted small">{t('alerts.noDestsYet')}</span>{/if}
				{/each}
				{#if formSpec.system}<span class="muted small">{t('alerts.systemPickHint')}</span>{/if}
			</fieldset>
		{/if}
		<label class="check">
			<input type="checkbox" class="switch" bind:checked={formEnabled} />
			{t('alerts.enabled')}
		</label>
		{#if formError}<p class="error small" role="alert">{formError}</p>{/if}
		<div class="row">
			<button class="btn btn-primary" disabled={formBusy}
				>{editing ? t('alerts.save') : t('alerts.addRule')}</button
			>
			<button type="button" class="btn" onclick={() => (drawerOpen = false)}
				>{t('common.cancel')}</button
			>
		</div>
	</form>
</Drawer>

<style>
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
	}
	tr.off td {
		color: var(--ink-2);
	}
	.break {
		overflow-wrap: anywhere;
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
	.legend-small {
		padding: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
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
	.strong {
		font-weight: 600;
	}
	.secret {
		padding: 10px 12px;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	tr.log-row td {
		height: auto;
		padding: 8px 12px 12px;
		white-space: normal;
	}
	table.log td,
	table.log th {
		height: auto;
	}
	table.log tr.failed td {
		color: var(--block);
	}
	table.log td.state {
		white-space: nowrap;
	}
</style>
