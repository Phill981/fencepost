<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import {
		ApiError,
		auth,
		hasControlPlane,
		onboardingApi,
		type ApiKeyOut,
		type Me,
		type SiteOut
	} from '$lib/api/auth';
	import { switchSite } from '$lib/api/site';
	import SdkSnippets from '$lib/components/install/SdkSnippets.svelte';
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
	import type { SdkStatus } from '$lib/types';
	import { timeAgo } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	const POLL_MS = 3000;

	let phase: 'loading' | 'ready' | 'unavailable' = $state('loading');
	let loadError = $state('');
	let me: Me | null = $state(null);
	let org: { id: string; name: string } | null = $state(null);
	let site: SiteOut | null = $state(null);
	let keys: ApiKeyOut[] = $state([]);
	let step: Step = $state('org');

	let busy = $state(false);
	let error = $state('');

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
				const sites = await onboardingApi.sites(org.id);
				site = sites.find((s) => s.id === saved?.siteId) ?? sites[0] ?? null;
			}
			if (site) keys = await onboardingApi.keys(site.id);
			step = resolveStep(
				{ orgId: org?.id ?? null, siteId: site?.id ?? null, keyCount: keys.length },
				saved?.step ?? null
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
			org = { id: created.id, name: created.name };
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
		<aside>
			<h1>{t('onb.title')}</h1>
			<p class="muted">{t('onb.fiveSteps')}</p>
			<ol class="steps" aria-label={t('onb.stepsLabel')}>
				{#each STEPS as s, i (s)}
					{@const st = stepState(s, step)}
					<li class={st} aria-current={st === 'current' ? 'step' : undefined}>
						<span class="num mono" aria-hidden="true">{st === 'done' ? '✓' : i + 1}</span>
						<span class="label">
							{STEP_LABEL[s]}{#if st === 'done'}<span class="sr-only"> ({t('onb.done')})</span>{/if}
							{#if st === 'done' && summary(s)}<span class="sum mono">{summary(s)}</span>{/if}
						</span>
					</li>
				{/each}
			</ol>
		</aside>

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
			{:else}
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
						<button type="button" class="btn btn-primary" onclick={finish}
							>{t('auth.openDash')}</button
						>
					{:else}
						<button type="button" class="btn" onclick={() => go('install')}
							>{t('common.back')}</button
						>
						<button type="button" class="btn" onclick={finish}>{t('onb.skip')}</button>
					{/if}
				</div>
			{/if}
		</section>
	</div>
{/if}

<style>
	.wizard {
		display: grid;
		grid-template-columns: 220px minmax(0, 640px);
		gap: 32px;
		justify-content: center;
	}
	aside h1 {
		margin-bottom: 2px;
	}
	.steps {
		list-style: none;
		padding: 0;
		margin: 20px 0 0;
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.steps li {
		display: flex;
		align-items: flex-start;
		gap: 10px;
		padding: 6px 8px;
		border-radius: var(--radius);
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.steps li.current {
		background: var(--bg-panel);
		color: var(--ink);
		font-weight: 600;
	}
	.steps li.done {
		color: var(--ink);
	}
	.num {
		flex: none;
		width: 18px;
		height: 18px;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		font-size: var(--text-xs);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		background: var(--bg-inset);
	}
	.done .num {
		background: var(--accent);
		border-color: var(--accent);
		color: var(--on-accent);
	}
	.label {
		display: flex;
		flex-direction: column;
		min-width: 0;
	}
	.sum {
		font-size: var(--text-xs);
		font-weight: 400;
		color: var(--ink-2);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.body {
		padding: 24px;
	}
	.body h2 {
		font-size: var(--text-lg);
		margin-bottom: 4px;
	}
	.body form {
		max-width: 420px;
	}
	.row {
		display: flex;
		gap: 8px;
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
		margin: 0 0 16px;
	}
	fieldset.region legend {
		margin-bottom: 4px;
	}
	fieldset.region label {
		display: flex;
		align-items: center;
		gap: 6px;
	}
	.secret {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 8px;
		margin-bottom: 16px;
		background: var(--bg-inset);
		border: 1px solid var(--rule);
		border-radius: var(--radius);
	}
	.secret code {
		flex: 1;
		word-break: break-all;
	}
	.wait {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 12px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		font-size: var(--text-sm);
	}
	.wait.ok {
		border: 1px solid var(--accent);
	}
	.dot {
		flex: none;
		width: 10px;
		height: 10px;
		border-radius: 2px;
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
