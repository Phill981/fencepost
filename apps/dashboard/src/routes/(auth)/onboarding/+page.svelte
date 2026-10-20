<script lang="ts">
	import { siteHref } from '$lib/hosts';
	import { onMount } from 'svelte';
	import { afterNavigate, goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import {
		ApiError,
		auth,
		hasControlPlane,
		onboardingApi,
		type ApiKeyOut,
		type Me,
		type MeOrg,
		type SiteOut
	} from '$lib/api/auth';
	import { fmtDay, openPortal, startCheckout } from '$lib/api/billing';
	import { switchSite } from '$lib/api/site';
	import SdkSnippets from '$lib/components/install/SdkSnippets.svelte';
	import { commissionNote, overageNote, tiers } from '$lib/marketing/pricing';
	import { planAllows } from '$lib/plans';
	import { PLAN_IDS, initialPlan, planStepAction } from '$lib/onboarding/plan';
	import {
		STEPS,
		STEP_LABEL,
		clearSaved,
		firstEventSeen,
		loadSaved,
		normalizeDomain,
		pickOrg,
		resolveStep,
		save,
		stepState,
		type Step
	} from '$lib/onboarding/wizard';
	import type { PlanId, SdkStatus } from '$lib/types';
	import type { PaidPlanId } from '$lib/plans';
	import { timeAgo } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	const POLL_MS = 3000;

	let phase: 'loading' | 'ready' | 'unavailable' = $state('loading');
	let loadError = $state('');
	let me: Me | null = $state(null);
	let org: MeOrg | null = $state(null);
	let site: SiteOut | null = $state(null);
	let keys: ApiKeyOut[] = $state([]);
	let step: Step = $state('org');

	let busy = $state(false);
	let error = $state('');

	// Checkout's "← Back" lands on /onboarding?status=cancelled: read once, then
	// dropped from the address bar so a reload does not repeat the notice.
	const returned = page.url.searchParams.get('status') === 'cancelled';
	afterNavigate(() => {
		if (page.url.searchParams.has('status')) replaceState('/onboarding', {});
	});

	// Plan step: the pricing-page choice (org.intended_plan), changeable here.
	let chosen: PlanId = $state('growth');
	const chosenTier = $derived(tiers().find((x) => x.id === chosen));
	const planKind = $derived(org ? planStepAction(org, chosen) : 'free');

	// Form fields
	let orgName = $state('');
	let siteName = $state('');
	let domain = $state('');
	let region: 'eu' | 'us' = $state('eu');
	let keyType: 'live' | 'test' = $state('live');
	/** Shown once, right after creation; gone after a reload by design. */
	let secret: string | null = $state(null);
	let copied = $state(false);

	let status: (SdkStatus & { demo?: boolean }) | null = $state(null);
	const seen = $derived(status ? firstEventSeen(status) : false);

	function persist() {
		if (!me) return;
		save({ userId: me.id, orgId: org?.id ?? null, siteId: site?.id ?? null, step });
	}

	function go(next: Step) {
		step = next;
		error = '';
		persist();
	}

	async function load() {
		phase = 'loading';
		if (!hasControlPlane()) {
			phase = 'unavailable';
			loadError = t('onb.noControl');
			return;
		}
		try {
			const config = await auth.config();
			if (config.open_dashboard) {
				await goto('/overview', { replaceState: true });
				return;
			}
			me = await auth.me();
			if (!me) {
				await goto('/login?next=%2Fonboarding', { replaceState: true });
				return;
			}
			const saved = loadSaved(me.id);
			org = pickOrg(me.orgs, saved?.orgId ?? null);
			if (org) {
				chosen = initialPlan(org);
				const sites = await onboardingApi.sites(org.id);
				site = sites.find((s) => s.id === saved?.siteId) ?? sites[0] ?? null;
			}
			if (site) keys = await onboardingApi.keys(site.id);
			step = resolveStep(
				{ orgId: org?.id ?? null, siteId: site?.id ?? null, keyCount: keys.length },
				saved?.step ?? null,
				returned
			);
			persist();
			phase = 'ready';
		} catch (err) {
			phase = 'unavailable';
			loadError = err instanceof ApiError ? err.message : t('onb.loadFailed');
		}
	}

	onMount(load);

	async function run(fn: () => Promise<void>) {
		error = '';
		busy = true;
		try {
			await fn();
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	const createOrg = (e: SubmitEvent) => {
		e.preventDefault();
		return run(async () => {
			const created = await onboardingApi.createOrg(orgName.trim());
			org = {
				id: created.id,
				name: created.name,
				plan: created.plan,
				intended_plan: created.intended_plan ?? null,
				role: 'owner'
			};
			chosen = initialPlan(org);
			go('site');
		});
	};

	const domainValue = $derived(normalizeDomain(domain));

	const createSite = (e: SubmitEvent) => {
		e.preventDefault();
		if (!org) return;
		const orgId = org.id;
		return run(async () => {
			site = await onboardingApi.createSite(orgId, {
				name: siteName.trim() || domainValue,
				domains: [domainValue],
				data_region: region
			});
			keys = [];
			go('key');
		});
	};

	const createKey = () => {
		if (!site) return;
		const siteId = site.id;
		return run(async () => {
			const created = await onboardingApi.createKey(siteId, keyType);
			secret = created.secret;
			keys = [created, ...keys];
			persist();
		});
	};

	async function copySecret() {
		if (!secret) return;
		try {
			await navigator.clipboard.writeText(secret);
			copied = true;
			setTimeout(() => (copied = false), 2000);
		} catch {
			copied = false;
		}
	}

	$effect(() => {
		if (step !== 'wait' || !site) return;
		const siteId = site.id;
		let stopped = false;
		const poll = async () => {
			try {
				const s = await onboardingApi.sdkStatus(siteId);
				if (!stopped) status = s;
			} catch {
				/* keep the last answer; the next poll retries */
			}
		};
		poll();
		const timer = setInterval(() => {
			if (!seen) poll();
		}, POLL_MS);
		return () => {
			stopped = true;
			clearInterval(timer);
		};
	});

	async function finish() {
		if (site) switchSite(site.id);
		clearSaved();
		await goto('/overview');
	}

	/* The select changes the stored intent too, so the choice survives a
	   reload or another browser; the billed plan only changes through Stripe. */
	function changePlan(e: Event) {
		const value = (e.currentTarget as HTMLSelectElement).value as PlanId;
		chosen = value;
		if (!org || (org.role !== 'owner' && org.role !== 'admin')) return;
		const orgId = org.id;
		run(async () => {
			await onboardingApi.setIntendedPlan(orgId, value);
			if (org) org.intended_plan = value;
		});
	}

	/* Checkout and portal leave for the hosted (FakeStripe) page; the site is
	   selected first so the dashboard-compat billing API resolves this org. */
	function leaveFor(url: () => Promise<string>) {
		if (site) switchSite(site.id);
		persist();
		return run(async () => {
			window.location.assign(await url());
		});
	}
	const checkout = () => leaveFor(() => startCheckout(chosen as PaidPlanId, 'onboarding'));
	const portal = () => leaveFor(() => openPortal());

	function summary(s: Step): string {
		if (s === 'org') return org?.name ?? '';
		if (s === 'site') return site ? (site.domains[0] ?? site.name) : '';
		if (s === 'key') return keys[0] ? `${keys[0].prefix}…` : '';
		return '';
	}
</script>

<svelte:head>
	<title>{t('onb.pageTitle')}</title>
</svelte:head>

{#if phase === 'loading'}
	<div class="panel auth-card" role="status"><p class="lede">{t('onb.loading')}</p></div>
{:else if phase === 'unavailable'}
	<div class="panel auth-card" role="alert">
		<h1>{t('onb.unavailable')}</h1>
		<p class="lede">{loadError}</p>
		<div class="row">
			<button type="button" class="btn btn-primary" onclick={load}>{t('auth.tryAgain')}</button>
			<a class="btn" href="/overview">{t('auth.openDash')}</a>
		</div>
	</div>
{:else}
	<div class="wizard">
		<header class="wizard-head">
			<h1>{t('onb.title')}</h1>
			<p class="muted">{t('onb.stepsLede')}</p>
		</header>
		<ol class="steps" aria-label={t('onb.stepsLabel')}>
			{#each STEPS as s, i (s)}
				{@const st = stepState(s, step)}
				<li class={st} aria-current={st === 'current' ? 'step' : undefined}>
					<span class="num" aria-hidden="true">{st === 'done' ? '✓' : i + 1}</span>
					<span class="label">
						{STEP_LABEL[s]}{#if st === 'done'}<span class="sr-only"> ({t('onb.done')})</span>{/if}
						{#if st === 'done' && summary(s)}<span class="sum mono">{summary(s)}</span>{/if}
					</span>
				</li>
			{/each}
		</ol>

		<section class="panel body">
			{#if step === 'org'}
				<h2>{t('onb.createOrgTitle')}</h2>
				<p class="lede">{t('onb.createOrgLede')}</p>
				<form onsubmit={createOrg}>
					<label class="field">
						{t('onb.orgName')}
						<input
							class="input"
							required
							maxlength="200"
							bind:value={orgName}
							placeholder="Acme GmbH"
						/>
					</label>
					{#if error}<p class="error" role="alert">{error}</p>{/if}
					<button class="btn btn-primary" type="submit" disabled={busy || !orgName.trim()}
						>{t('onb.createOrg')}</button
					>
				</form>
			{:else if step === 'site'}
				<h2>{t('onb.addSiteTitle')}</h2>
				<p class="lede">{t('onb.addSiteLede')}</p>
				<form onsubmit={createSite}>
					<label class="field">
						{t('onb.domain')}
						<input
							class="input mono"
							required
							bind:value={domain}
							placeholder="shop.example.com"
							aria-invalid={domain.trim() !== '' && !domainValue}
							aria-describedby="domain-hint"
						/>
						<span class="hint warn" id="domain-hint" aria-live="polite"
							>{domain.trim() && !domainValue ? t('onb.domainHint') : ''}</span
						>
					</label>
					<label class="field">
						{t('onb.name')} <span class="muted">{t('onb.optional')}</span>
						<input class="input" maxlength="200" bind:value={siteName} placeholder={domainValue} />
					</label>
					<fieldset class="field region">
						<legend>{t('onb.dataRegion')}</legend>
						<label
							><input type="radio" name="region" value="eu" bind:group={region} /> EU
							<span class="muted">{t('onb.euNote')}</span></label
						>
						<label
							><input type="radio" name="region" value="us" bind:group={region} /> US
							<span class="muted">{t('onb.usNote')}</span></label
						>
						<span class="hint">{t('onb.regionHint')}</span>
					</fieldset>
					{#if error}<p class="error" role="alert">{error}</p>{/if}
					<button class="btn btn-primary" type="submit" disabled={busy || !domainValue}
						>{t('onb.createSite')}</button
					>
				</form>
			{:else if step === 'key'}
				<h2>{t('onb.keyTitle')}</h2>
				{#if secret}
					<p class="lede">
						{t('onb.copyNow1')}
						<span class="mono">FENCEPOST_SITE_KEY</span>
						{t('onb.copyNow2')}
					</p>
					<div class="secret">
						<code class="mono" data-testid="key-secret">{secret}</code>
						<button type="button" class="btn" aria-label={t('onb.copyKey')} onclick={copySecret}
							>{copied ? t('common.copied') : t('common.copy')}</button
						>
					</div>
					<div class="row">
						<button type="button" class="btn btn-primary" onclick={() => go('install')}
							>{t('onb.stored')}</button
						>
					</div>
				{:else}
					{#if keys.length > 0}
						<p class="lede">
							{t('onb.hasKey1')}<span class="mono">{keys[0].prefix}…</span>{t('onb.hasKey2')}
						</p>
					{:else}
						<p class="lede">{t('onb.keyLede')}</p>
					{/if}
					<fieldset class="field region">
						<legend>{t('onb.keyType')}</legend>
						<label
							><input type="radio" name="keytype" value="live" bind:group={keyType} />
							{t('onb.live')}
							<span class="muted">{t('onb.liveNote')}</span></label
						>
						<label
							><input type="radio" name="keytype" value="test" bind:group={keyType} />
							{t('onb.test')}
							<span class="muted">{t('onb.testNote')}</span></label
						>
					</fieldset>
					{#if error}<p class="error" role="alert">{error}</p>{/if}
					<div class="row">
						<button type="button" class="btn btn-primary" disabled={busy} onclick={createKey}
							>{keys.length > 0 ? t('onb.createAnother') : t('onb.createKey')}</button
						>
						{#if keys.length > 0}
							<button type="button" class="btn" onclick={() => go('install')}
								>{t('common.continue')}</button
							>
						{/if}
					</div>
				{/if}
			{:else if step === 'install'}
				<h2>{t('onb.installTitle')}</h2>
				<p class="lede">
					{t('onb.install1')} <span class="mono">FENCEPOST_SITE_KEY</span>{t('onb.install2')}
				</p>
				<SdkSnippets />
				<div class="row" style="margin-top: 16px;">
					<button type="button" class="btn btn-primary" onclick={() => go('wait')}
						>{t('onb.deployed')}</button
					>
					<button type="button" class="btn" onclick={() => go('key')}>{t('common.back')}</button>
				</div>
			{:else if step === 'wait'}
				<h2>{t('onb.waitTitle')}</h2>
				<div class="wait" class:ok={seen} role="status" aria-live="polite">
					<span class="dot" class:pulse={!seen} aria-hidden="true"></span>
					{#if seen && status}
						<span>
							<strong>{t('onb.reported')}</strong>
							{#if status.lastSeen}<span class="muted"> · {timeAgo(status.lastSeen)}</span>{/if}
						</span>
					{:else}
						<span
							>{t('onb.send1')} <span class="mono">{site?.domains[0] ?? t('onb.yourApp')}</span>{t(
								'onb.send2'
							)}</span
						>
					{/if}
				</div>
				<div class="row" style="margin-top: 16px;">
					{#if seen}
						<button type="button" class="btn btn-primary" onclick={() => go('plan')}
							>{t('common.continue')}</button
						>
					{:else}
						<button type="button" class="btn" onclick={() => go('install')}
							>{t('common.back')}</button
						>
						<button type="button" class="btn" onclick={() => go('plan')}>{t('onb.skip')}</button>
					{/if}
				</div>
			{:else}
				<h2>{t('onb.planTitle')}</h2>
				<p class="lede">{t('onb.planLede')}</p>
				{#if returned}
					<p class="notice notice-row" role="status">{t('onb.planCancelled')}</p>
				{/if}
				<div class="plan-pick">
					<label class="field plan-select">
						{t('onb.planLabel')}
						<select class="input" value={chosen} onchange={changePlan} disabled={busy}>
							{#each PLAN_IDS as id (id)}
								{@const tier = tiers().find((x) => x.id === id)}
								<option value={id}>{tier?.name ?? id}</option>
							{/each}
						</select>
					</label>
					<a class="compare" href={siteHref('/pricing')} target="_blank" rel="noopener"
						>{t('onb.comparePlans')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
					>
				</div>
				{#if chosenTier}
					<div class="plan-card panel-inset" data-testid="plan-card">
						<p class="plan-name">
							<strong>{chosenTier.name}</strong>
							{#if org?.intended_plan === chosen}
								<span class="muted">· {t('onb.planChosen')}</span>
							{/if}
						</p>
						<p class="plan-price mono">
							{chosen === 'free'
								? t('onb.planNothingToPay')
								: t('onb.planPrice', { price: chosenTier.price, period: chosenTier.period })}
						</p>
						<ul class="plan-feats muted">
							{#each chosenTier.features as feat (feat)}
								<li>{feat}</li>
							{/each}
						</ul>
					</div>
				{/if}
				{#if chosen !== 'free'}
					<p class="hint" data-testid="plan-overage">{overageNote()}</p>
				{/if}
				{#if planAllows(chosen, 'pay_per_crawl')}
					<p class="hint">{commissionNote()}</p>
				{/if}
				{#if planKind === 'checkout'}
					<p class="hint">{t('onb.planCheckoutNote')}</p>
				{:else if planKind === 'trial'}
					<p class="hint" data-testid="plan-trial">
						{t('onb.planTrial', { date: org?.trial_ends_at ? fmtDay(org.trial_ends_at) : '' })}
					</p>
				{:else if planKind === 'free'}
					<p class="hint">{t('onb.planFree')}</p>
				{:else if planKind === 'portal'}
					<p class="hint">{t('onb.planPortal')}</p>
				{:else}
					<p class="hint">{t('onb.planOwnerOnly')}</p>
				{/if}
				{#if error}<p class="error" role="alert">{error}</p>{/if}
				<div class="row" style="margin-top: 16px;">
					{#if planKind === 'checkout'}
						<button type="button" class="btn btn-primary" disabled={busy} onclick={checkout}
							>{busy ? t('billing.opening') : t('onb.planCheckout')}</button
						>
						<button type="button" class="btn" disabled={busy} onclick={finish}
							>{t('onb.skip')}</button
						>
					{:else if planKind === 'portal'}
						<button type="button" class="btn btn-primary" disabled={busy} onclick={portal}
							>{busy ? t('billing.opening') : t('onb.planManage')}</button
						>
						<button type="button" class="btn" disabled={busy} onclick={finish}
							>{t('auth.openDash')}</button
						>
					{:else}
						<button type="button" class="btn btn-primary" disabled={busy} onclick={finish}
							>{t('auth.openDash')}</button
						>
					{/if}
					<button type="button" class="btn" disabled={busy} onclick={() => go('wait')}
						>{t('common.back')}</button
					>
				</div>
			{/if}
		</section>
	</div>
{/if}

<style>
	.wizard {
		max-width: 760px;
		margin: 0 auto;
		display: flex;
		flex-direction: column;
		gap: 24px;
		animation: fade-up 0.4s var(--ease) both;
	}
	.wizard-head {
		text-align: center;
	}
	.wizard-head h1 {
		font-size: var(--text-2xl);
		margin-bottom: 6px;
	}
	.wizard-head .muted {
		font-size: var(--text-md);
	}
	/* Horizontal stepper: numbered dots joined by a line */
	.steps {
		list-style: none;
		padding: 0;
		margin: 0;
		display: grid;
		grid-template-columns: repeat(6, minmax(0, 1fr));
		gap: 4px;
	}
	.steps li {
		position: relative;
		display: flex;
		flex-direction: column;
		align-items: center;
		gap: 8px;
		padding: 0 4px;
		font-size: var(--text-xs);
		font-weight: 500;
		color: var(--ink-2);
		text-align: center;
	}
	.steps li::before {
		content: '';
		position: absolute;
		top: 13px;
		left: 50%;
		width: 100%;
		height: 2px;
		background: var(--border-strong);
		z-index: 0;
	}
	.steps li:last-child::before {
		display: none;
	}
	.steps li.done::before {
		background: var(--accent);
	}
	.steps li.current {
		color: var(--ink);
		font-weight: 600;
	}
	.steps li.done {
		color: var(--ink);
	}
	.num {
		position: relative;
		z-index: 1;
		flex: none;
		width: 28px;
		height: 28px;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		font-size: var(--text-xs);
		font-weight: 600;
		border: 2px solid var(--border-strong);
		border-radius: 50%;
		background: var(--bg);
		color: var(--ink-2);
		transition:
			background var(--dur) var(--ease),
			border-color var(--dur) var(--ease),
			color var(--dur) var(--ease);
	}
	.current .num {
		border-color: var(--accent-text);
		color: var(--accent-text);
		box-shadow: 0 0 0 4px var(--accent-tint);
	}
	.done .num {
		background: var(--accent);
		border-color: var(--accent);
		color: var(--on-accent);
	}
	.label {
		display: flex;
		flex-direction: column;
		align-items: center;
		min-width: 0;
		max-width: 100%;
	}
	.sum {
		font-size: 11px;
		font-weight: 400;
		color: var(--ink-2);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		max-width: 100%;
	}
	.body {
		padding: 32px 36px 36px;
	}
	.body h2 {
		font-size: var(--text-xl);
		letter-spacing: -0.02em;
		margin-bottom: 6px;
	}
	.body :global(.lede) {
		margin-bottom: 22px;
	}
	.body form {
		max-width: 440px;
	}
	.row {
		display: flex;
		gap: 10px;
	}
	.row a {
		text-decoration: none;
	}
	.hint {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.hint.warn {
		color: var(--warn);
	}
	fieldset.region {
		border: none;
		padding: 0;
		margin: 0 0 20px;
	}
	fieldset.region legend {
		margin-bottom: 8px;
		font-weight: 500;
	}
	fieldset.region label {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 4px 0;
		font-weight: 400;
	}
	.secret {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 12px 14px;
		margin-bottom: 20px;
		background: var(--bg-panel);
		border-radius: var(--radius);
	}
	.secret code {
		flex: 1;
		word-break: break-all;
	}
	.wait {
		display: flex;
		align-items: center;
		gap: 12px;
		padding: 14px 16px;
		border: 1px dashed var(--border-strong);
		border-radius: var(--radius);
		font-size: var(--text-sm);
		transition: border-color var(--dur) var(--ease);
	}
	.notice {
		margin: 0 0 20px;
	}
	.plan-pick {
		display: flex;
		align-items: flex-end;
		gap: 16px;
		margin-bottom: 14px;
	}
	.plan-select {
		margin: 0;
		width: 240px;
	}
	.compare {
		font-size: var(--text-sm);
		padding-bottom: 9px;
	}
	.plan-card {
		padding: 16px 18px;
		max-width: 440px;
		margin-bottom: 14px;
		background: var(--surface-2);
	}
	.plan-name {
		margin: 0;
	}
	.plan-price {
		margin: 2px 0 10px;
		font-size: var(--text-lg);
		font-weight: 600;
	}
	.plan-feats {
		list-style: none;
		margin: 0;
		padding: 0;
		font-size: var(--text-sm);
	}
	.plan-feats li {
		padding: 2px 0;
	}
	.wait.ok {
		border: 1px solid var(--accent);
		background: var(--accent-tint);
	}
	.dot {
		flex: none;
		width: 10px;
		height: 10px;
		border-radius: 50%;
		background: var(--ink-2);
	}
	.wait.ok .dot {
		background: var(--accent);
	}
	@media (prefers-reduced-motion: no-preference) {
		.dot.pulse {
			animation: pulse 1.6s ease-in-out infinite;
		}
	}
	@keyframes pulse {
		50% {
			opacity: 0.3;
		}
	}
</style>
