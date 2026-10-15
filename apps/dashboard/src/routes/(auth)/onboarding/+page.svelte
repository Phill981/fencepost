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
			loadError = 'No control plane is configured, so there is nothing to set up.';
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
			loadError = err instanceof ApiError ? err.message : 'Could not load your account.';
		}
	}

	onMount(load);

	async function run(fn: () => Promise<void>) {
		error = '';
		busy = true;
		try {
			await fn();
		} catch (err) {
			error = err instanceof ApiError ? err.message : 'Something went wrong. Try again.';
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
	<title>Set up · Fencepost</title>
</svelte:head>

{#if phase === 'loading'}
	<div class="panel auth-card"><p class="lede">Loading your account…</p></div>
{:else if phase === 'unavailable'}
	<div class="panel auth-card" role="alert">
		<h1>Setup is not available</h1>
		<p class="lede">{loadError}</p>
		<div class="row">
			<button type="button" class="btn btn-primary" onclick={load}>Try again</button>
			<a class="btn" href="/overview">Open dashboard</a>
		</div>
	</div>
{:else}
	<div class="wizard">
		<aside>
			<h1>Set up Fencepost</h1>
			<p class="muted">Five steps, about five minutes.</p>
			<ol class="steps">
				{#each STEPS as s, i (s)}
					{@const st = stepState(s, step)}
					<li class={st} aria-current={st === 'current' ? 'step' : undefined}>
						<span class="num mono">{st === 'done' ? '✓' : i + 1}</span>
						<span class="label">
							{STEP_LABEL[s]}
							{#if st === 'done' && summary(s)}<span class="sum mono">{summary(s)}</span>{/if}
						</span>
					</li>
				{/each}
			</ol>
		</aside>

		<section class="panel body">
			{#if step === 'org'}
				<h2>Create your organisation</h2>
				<p class="lede">Sites, members and billing belong to an organisation.</p>
				<form onsubmit={createOrg}>
					<label class="field">
						Organisation name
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
						>Create organisation</button
					>
				</form>
			{:else if step === 'site'}
				<h2>Add your first site</h2>
				<p class="lede">One site per app or domain you want to protect.</p>
				<form onsubmit={createSite}>
					<label class="field">
						Domain
						<input
							class="input mono"
							required
							bind:value={domain}
							placeholder="shop.example.com"
							aria-invalid={domain.trim() !== '' && !domainValue}
						/>
						{#if domain.trim() && !domainValue}
							<span class="hint warn">Enter a domain like example.com</span>
						{/if}
					</label>
					<label class="field">
						Name <span class="muted">(optional)</span>
						<input class="input" maxlength="200" bind:value={siteName} placeholder={domainValue} />
					</label>
					<fieldset class="field region">
						<legend>Data region</legend>
						<label
							><input type="radio" name="region" value="eu" bind:group={region} /> EU
							<span class="muted">Germany / Finland · default</span></label
						>
						<label
							><input type="radio" name="region" value="us" bind:group={region} /> US
							<span class="muted">United States</span></label
						>
						<span class="hint"
							>This site's request events are stored and processed only in this region, and it is
							fixed once the site has data.</span
						>
					</fieldset>
					{#if error}<p class="error" role="alert">{error}</p>{/if}
					<button class="btn btn-primary" type="submit" disabled={busy || !domainValue}
						>Create site</button
					>
				</form>
			{:else if step === 'key'}
				<h2>Create an API key</h2>
				{#if secret}
					<p class="lede">
						Copy it now: this is the only time the full key is shown. Store it as
						<span class="mono">FENCEPOST_SITE_KEY</span> in your app's environment.
					</p>
					<div class="secret">
						<code class="mono" data-testid="key-secret">{secret}</code>
						<button type="button" class="btn" onclick={copySecret}
							>{copied ? 'Copied' : 'Copy'}</button
						>
					</div>
					<div class="row">
						<button type="button" class="btn btn-primary" onclick={() => go('install')}
							>I stored it, continue</button
						>
					</div>
				{:else}
					{#if keys.length > 0}
						<p class="lede">
							This site already has a key (<span class="mono">{keys[0].prefix}…</span>). Its secret
							was shown once when it was created; if you did not store it, create another one.
						</p>
					{:else}
						<p class="lede">The SDK uses this key to identify your site.</p>
					{/if}
					<fieldset class="field region">
						<legend>Key type</legend>
						<label
							><input type="radio" name="keytype" value="live" bind:group={keyType} /> Live
							<span class="muted">production traffic</span></label
						>
						<label
							><input type="radio" name="keytype" value="test" bind:group={keyType} /> Test
							<span class="muted">staging and local development</span></label
						>
					</fieldset>
					{#if error}<p class="error" role="alert">{error}</p>{/if}
					<div class="row">
						<button type="button" class="btn btn-primary" disabled={busy} onclick={createKey}
							>{keys.length > 0 ? 'Create another key' : 'Create key'}</button
						>
						{#if keys.length > 0}
							<button type="button" class="btn" onclick={() => go('install')}>Continue</button>
						{/if}
					</div>
				{/if}
			{:else if step === 'install'}
				<h2>Install the SDK</h2>
				<p class="lede">
					Add the middleware to your app and set <span class="mono">FENCEPOST_SITE_KEY</span>. New
					sites start in monitor mode, so nothing is blocked yet.
				</p>
				<SdkSnippets />
				<div class="row" style="margin-top: 16px;">
					<button type="button" class="btn btn-primary" onclick={() => go('wait')}
						>I deployed it</button
					>
					<button type="button" class="btn" onclick={() => go('key')}>Back</button>
				</div>
			{:else}
				<h2>Waiting for the first event</h2>
				<div class="wait" class:ok={seen} role="status" aria-live="polite">
					<span class="dot" class:pulse={!seen}></span>
					{#if seen && status}
						<span>
							<strong>Your SDK reported in</strong>
							{#if status.lastSeen}<span class="muted"> · {timeAgo(status.lastSeen)}</span>{/if}
						</span>
					{:else}
						<span
							>Send a request to <span class="mono">{site?.domains[0] ?? 'your app'}</span>; this
							turns green when the SDK reaches Fencepost.</span
						>
					{/if}
				</div>
				<div class="row" style="margin-top: 16px;">
					{#if seen}
						<button type="button" class="btn btn-primary" onclick={finish}>Open dashboard</button>
					{:else}
						<button type="button" class="btn" onclick={() => go('install')}>Back</button>
						<button type="button" class="btn" onclick={finish}>Skip for now</button>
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
