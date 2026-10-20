<script lang="ts">
	import { siteLink } from '$lib/marketing/lang';
	import { currentHosts } from '$lib/hosts';
	import Logo from '$lib/components/Logo.svelte';
	import '../../app.css';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import { auth, hasControlPlane, type Me } from '$lib/api/auth';
	import { controlHealth, resetHealth } from '$lib/api/health.svelte';
	import { decideGuard, mfaDue, mfaLocked } from '$lib/auth/guard';
	import MfaSection from '$lib/components/settings/MfaSection.svelte';
	import { fmtDateTime } from '$lib/utils/format';
	import { loginHref } from '$lib/auth/next';
	import { session } from '$lib/auth/session.svelte';
	import { selectedSite, selectSite, switchSite } from '$lib/api/site';
	import Icon, { type IconName } from '$lib/components/Icon.svelte';
	import NewFlagModal from '$lib/components/NewFlagModal.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { flags } from '$lib/flags.svelte';
	import TourOverlay from '$lib/tour/TourOverlay.svelte';
	import ReacceptModal from '$lib/legal/ReacceptModal.svelte';
	import { autoStart, startTour, tour } from '$lib/tour/tour.svelte';
	import { chooseLocale } from '$lib/auth/locale';
	import { i18n, LOCALE_NAME, LOCALES, t, type MessageKey } from '$lib/i18n';
	import { focusables } from '$lib/a11y/focusTrap';
	import { tick } from 'svelte';
	import { afterNavigate } from '$app/navigation';
	import type { Site } from '$lib/types';
	import { refreshData, ui } from '$lib/ui.svelte';
	import { loadPlan } from '$lib/plans/store.svelte';
	import { initials as initialsOf } from '$lib/account/initials';
	import { setDisplayTimeZone } from '$lib/utils/format';

	let { children } = $props();

	type NavItem = { href: string; label: MessageKey; key: string; icon: IconName };
	const NAV: { label: MessageKey; items: NavItem[] }[] = [
		{
			label: 'nav.groupMonitor',
			items: [
				{ href: '/overview', label: 'nav.overview', key: 'o', icon: 'overview' },
				{ href: '/traffic', label: 'nav.traffic', key: 't', icon: 'traffic' },
				{ href: '/bots', label: 'nav.bots', key: 'b', icon: 'bots' },
				{ href: '/blocked', label: 'nav.blocked', key: 'k', icon: 'blocked' },
				{ href: '/flagged', label: 'nav.flagged', key: 'f', icon: 'flagged' }
			]
		},
		{
			label: 'nav.groupControl',
			items: [
				{ href: '/policies', label: 'nav.policies', key: 'p', icon: 'policies' },
				{ href: '/alerts', label: 'nav.alerts', key: 'a', icon: 'alerts' },
				{ href: '/install', label: 'nav.install', key: 'i', icon: 'install' }
			]
		},
		{
			label: 'nav.groupGrow',
			items: [
				{ href: '/visibility', label: 'nav.visibility', key: 'v', icon: 'visibility' },
				{ href: '/analytics-check', label: 'nav.analyticsCheck', key: '', icon: 'analytics' },
				{ href: '/monetize', label: 'nav.monetize', key: 'e', icon: 'monetize' }
			]
		},
		{
			label: 'nav.groupAccount',
			items: [
				{ href: '/portfolio', label: 'nav.portfolio', key: 'm', icon: 'portfolio' },
				{ href: '/billing', label: 'nav.billing', key: '', icon: 'billing' },
				{ href: '/settings', label: 'nav.settings', key: '', icon: 'settings' }
			]
		}
	];

	/* Two letters for the avatar ($lib/account/initials; Settings shows the same). */
	const initials = $derived(initialsOf(session.me));

	/* Guard ($lib/auth/guard): nothing of the product renders — not even the
	   shell — until /auth/me says who is here; without a session the visitor
	   goes to sign-in, without a control plane or with an unreachable one the
	   page says so. There is no mock or open mode. */
	let ready = $state(false);
	let unavailable: 'not-configured' | 'unreachable' | null = $state(null);

	async function runGuard() {
		unavailable = null;
		const path = page.url.pathname + page.url.search;
		const configured = hasControlPlane();
		const me: Me | null | 'error' = configured
			? await auth.me().catch(() => 'error' as const)
			: null;
		const result = decideGuard({ controlConfigured: configured, me, path });
		if (result.kind === 'redirect') {
			await goto(result.to, { replaceState: true });
			return;
		}
		if (result.kind === 'unavailable') {
			unavailable = result.reason;
			return;
		}
		session.mode = result.mode;
		session.me = me && me !== 'error' ? me : null;
		setDisplayTimeZone(session.me?.timezone);
		resetHealth();
		ready = true;
		void loadPlan(true);
	}

	$effect(() => {
		if (!ready) void runGuard();
	});

	/* A data call answered 401: the session ended (logout elsewhere, expiry). */
	$effect(() => {
		if (!ready || !controlHealth.unauthorized) return;
		ready = false;
		session.me = null;
		session.mode = null;
		void goto(loginHref(page.url.pathname + page.url.search), { replaceState: true });
	});

	/* An org requires two-factor and its deadline passed (a data call answered
	   403 org_mfa_required, or /auth/me says so): only enrolment renders. The
	   control plane enforces it; this is the screen that goes with it. */
	// Sticky: activating two-factor flips `mfa_enabled` before the recovery
	// codes have been shown; the gate closes only once they are acknowledged.
	let locked = $state(false);
	$effect(() => {
		if (mfaLocked(session.me)) locked = true;
	});
	const mfaDeadline = $derived(mfaDue(session.me));
	async function refreshMe() {
		const me = await auth.me().catch(() => null);
		if (me) session.me = me;
	}
	$effect(() => {
		if (!ready || !controlHealth.mfaRequired) return;
		controlHealth.mfaRequired = false;
		void refreshMe();
	});
	async function afterEnrol() {
		await refreshMe();
		locked = mfaLocked(session.me);
		resetHealth();
		loadSites();
		refreshData();
	}

	function retryData() {
		resetHealth();
		refreshData();
	}

	/* The org's entitlements follow the selected site (its org may differ). */
	let planSite: string | null | undefined = undefined;
	$effect(() => {
		const site = ui.siteId;
		if (!ready) return;
		if (planSite !== undefined && planSite !== site) void loadPlan(true);
		planSite = site;
	});

	/* First-login tour ($lib/tour): once the guard has decided, and again after
	   every navigation. The URL is the one navigated to, taken before the page
	   mounts: Billing drops its `?status=` with replaceState at once, and that
	   Checkout return defers the tour to the next page. */
	let navUrl = $state(page.url.pathname + page.url.search);
	afterNavigate((nav) => {
		if (nav.to) navUrl = nav.to.url.pathname + nav.to.url.search;
	});
	$effect(() => {
		if (!ready || tour.active) return;
		void session.me;
		autoStart(navUrl);
	});

	async function replayTour() {
		closeMenu();
		await tick();
		startTour({ replay: true });
	}

	let menuOpen = $state(false);
	let menuButton: HTMLButtonElement | undefined = $state();
	let menuEl: HTMLDivElement | undefined = $state();

	async function openMenu() {
		menuOpen = true;
		await tick();
		if (menuEl) focusables(menuEl)[0]?.focus();
	}
	function closeMenu(restore = true) {
		menuOpen = false;
		if (restore) menuButton?.focus();
	}
	/* Escape closes and returns focus to the button; arrows move between items. */
	function onMenuKeydown(e: KeyboardEvent) {
		if (!menuEl) return;
		if (e.key === 'Escape') {
			e.preventDefault();
			e.stopPropagation();
			closeMenu();
			return;
		}
		if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Home' && e.key !== 'End') return;
		const items = focusables(menuEl);
		if (items.length === 0) return;
		e.preventDefault();
		const i = items.indexOf(document.activeElement as HTMLElement);
		const next =
			e.key === 'Home'
				? 0
				: e.key === 'End'
					? items.length - 1
					: (i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
		items[next].focus();
	}

	async function signOut() {
		menuOpen = false;
		await auth.logout().catch(() => undefined);
		session.me = null;
		session.mode = null;
		// Two hosts: signing out leaves the product for the website.
		if (currentHosts()) location.assign(siteLink('/'));
		else await goto('/login');
	}

	let sites: Site[] = $state([]);
	// The remembered site wins; once the site list arrives, an unknown id (other
	// account, deleted site) falls back to the first site the caller can see.
	const remembered = selectedSite();
	if (remembered) ui.siteId = remembered;
	// Without a remembered site the page waits for the list: rendering it first
	// and switching to the first site afterwards would remount it (see the
	// {#key} below) and drop whatever the user clicked in between.
	let siteResolved = $state(Boolean(remembered));
	function loadSites() {
		api
			.sites()
			.then((s) => {
				sites = s;
				if (s.length === 0) return;
				if (!s.some((x) => x.id === ui.siteId)) switchSite(s[0].id);
				else if (!selectedSite()) selectSite(ui.siteId);
			})
			.catch(() => undefined)
			.finally(() => (siteResolved = true));
	}
	$effect(() => {
		if (ready) loadSites();
	});

	/* Keyboard: "/" focuses search, "g" then m/o/t/b/p/k/v/e/f jumps, Esc handled by drawers. */
	let pendingG = $state(false);
	let gTimer: ReturnType<typeof setTimeout> | undefined;

	function onkeydown(e: KeyboardEvent) {
		const target = e.target as HTMLElement;
		const typing =
			target instanceof HTMLInputElement ||
			target instanceof HTMLTextAreaElement ||
			target instanceof HTMLSelectElement ||
			target.isContentEditable;
		if (typing || tour.active) return;

		if (e.key === '/') {
			const search = document.querySelector<HTMLInputElement>('[data-search]');
			if (search) {
				e.preventDefault();
				search.focus();
			}
			return;
		}
		if (pendingG) {
			pendingG = false;
			clearTimeout(gTimer);
			const jump: Record<string, string> = {
				m: '/portfolio',
				o: '/overview',
				t: '/traffic',
				b: '/bots',
				p: '/policies',
				k: '/blocked',
				v: '/visibility',
				e: '/monetize',
				f: '/flagged'
			};
			if (jump[e.key]) {
				e.preventDefault();
				goto(jump[e.key]);
			}
			return;
		}
		if (e.key === 'g') {
			pendingG = true;
			clearTimeout(gTimer);
			gTimer = setTimeout(() => (pendingG = false), 1200);
			return;
		}
		if (e.key === 'r' && !e.metaKey && !e.ctrlKey) {
			e.preventDefault();
			refreshData();
		}
	}

	const isActive = (href: string) =>
		href === '/' ? page.url.pathname === '/' : page.url.pathname.startsWith(href);
</script>

<svelte:head>
	<title>Fencepost</title>
</svelte:head>

<svelte:window
	{onkeydown}
	onclick={(e) => {
		if (menuOpen && !(e.target as HTMLElement).closest('.org-menu')) menuOpen = false;
	}}
	onfocusin={(e) => {
		if (menuOpen && !(e.target as HTMLElement).closest?.('.org-menu')) menuOpen = false;
	}}
/>

{#if !ready}
	<main class="gate" id="main" tabindex="-1">
		{#if unavailable}
			<div class="panel gate-card" role="alert">
				<Logo height={22} label="Fencepost" />
				<h1>
					{unavailable === 'not-configured' ? t('gate.notConfigured') : t('gate.unreachable')}
				</h1>
				<p class="muted">
					{#if unavailable === 'not-configured'}
						{t('gate.notConfigured1')}<span class="mono">PUBLIC_CONTROL_URL</span>{t(
							'gate.notConfigured2'
						)}
					{:else}
						{t('gate.unreachableBody')}
					{/if}
				</p>
				{#if unavailable === 'unreachable'}
					<button type="button" class="btn btn-primary" onclick={() => runGuard()}
						>{t('auth.tryAgain')}</button
					>
				{/if}
			</div>
		{:else}
			<p class="muted" role="status">{t('gate.checking')}</p>
		{/if}
	</main>
{:else if locked}
	<main class="gate mfa-gate" id="main" tabindex="-1" data-testid="mfa-required">
		<div class="mfa-gate-card">
			<div class="panel gate-card">
				<Logo height={22} label="Fencepost" />
				<h1>{t('orgmfa.gateTitle')}</h1>
				<p class="muted">{t('orgmfa.gateBody')}</p>
				<button type="button" class="btn" onclick={signOut}>{t('menu.signOut')}</button>
			</div>
			<MfaSection ondone={afterEnrol} />
		</div>
	</main>
{:else}
	<a class="skip-link" href="#main">{t('a11y.skipToContent')}</a>

	<div class="shell">
		<nav class="rail" aria-label={t('nav.primary')}>
			<a class="brand" href="/overview" aria-label="Fencepost">
				<Logo height={24} label="Fencepost" />
			</a>

			<div class="nav-scroll">
				{#each NAV as group (group.label)}
					<p class="group-label" aria-hidden="true">{t(group.label)}</p>
					<ul aria-label={t(group.label)}>
						{#each group.items as item (item.href)}
							<li>
								<a
									href={item.href}
									class:active={isActive(item.href)}
									aria-current={isActive(item.href) ? 'page' : undefined}
								>
									<Icon name={item.icon} size={17} />
									<span class="nav-label">{t(item.label)}</span>
									{#if item.href === '/flagged' && Object.keys(flags).length > 0}
										<span class="count" aria-hidden="true">{Object.keys(flags).length}</span>
										<span class="sr-only"
											>({t('nav.flaggedCount', { count: Object.keys(flags).length })})</span
										>
									{:else if item.key && 'motbpkvf'.includes(item.key)}
										<kbd aria-hidden="true">g {item.key}</kbd>
									{/if}
								</a>
							</li>
						{/each}
					</ul>
				{/each}
			</div>

			<div class="help-row" role="group" aria-label={t('nav.help')}>
				<a href={siteLink('/docs')} target="_blank" rel="noopener"
					><Icon name="docs" size={15} />{t('nav.docs')}<span class="sr-only">
						{t('auth.opensNewTab')}</span
					></a
				>
				<button type="button" onclick={replayTour}
					><Icon name="help" size={15} />{t('tour.replay')}</button
				>
			</div>
		</nav>

		<div class="main-col">
			<header class="topbar">
				<div class="site-switcher" data-tour="site-switcher">
					<span class="site-glyph" aria-hidden="true"><Icon name="globe" size={15} /></span>
					<select
						class="input site-select"
						aria-label={t('nav.site')}
						onchange={(e) => switchSite(e.currentTarget.value)}
					>
						{#each sites as s (s.id)}
							<option value={s.id} selected={s.id === ui.siteId}>{s.name}</option>
						{/each}
					</select>
				</div>

				<div class="topbar-end">
					<ThemeToggle />
					<div class="org-menu">
						<button
							type="button"
							class="who-btn"
							aria-haspopup="menu"
							aria-expanded={menuOpen}
							aria-controls="user-menu"
							bind:this={menuButton}
							onclick={() => (menuOpen ? closeMenu(false) : openMenu())}
						>
							<span class="sr-only">{t('menu.account')}:</span>
							<span class="avatar" aria-hidden="true">{initials}</span>
							<span class="who">
								<span class="org"
									>{session.me ? (session.me.orgs[0]?.name ?? t('menu.noOrg')) : 'Acme Dev'}</span
								>
								<span class="user">{session.me ? session.me.email : 'you@example.com'}</span>
							</span>
							<Icon name="chevron-down" size={14} />
						</button>
						{#if menuOpen}
							<div
								id="user-menu"
								class="user-menu"
								role="menu"
								tabindex="-1"
								aria-label={t('menu.account')}
								bind:this={menuEl}
								onkeydown={onMenuKeydown}
							>
								{#if session.me?.name}<div class="menu-name" role="none">
										{session.me.name}
									</div>{/if}
								<a role="menuitem" href="/settings" onclick={() => (menuOpen = false)}
									><Icon name="settings" size={15} />{t('menu.settings')}</a
								>
								<button type="button" role="menuitem" onclick={replayTour}
									><Icon name="help" size={15} />{t('tour.replay')}</button
								>
								<div class="menu-lang" role="group" aria-label={t('menu.language')}>
									<span class="menu-lang-label" aria-hidden="true">{t('menu.language')}</span>
									<span class="seg lang-pair">
										{#each LOCALES as l (l)}
											<button
												type="button"
												role="menuitemradio"
												aria-checked={i18n.locale === l}
												lang={l}
												class="seg-btn"
												onclick={() => chooseLocale(l)}>{LOCALE_NAME[l]}</button
											>
										{/each}
									</span>
								</div>
								{#if session.me}
									<button type="button" role="menuitem" class="sign-out" onclick={signOut}
										><Icon name="logout" size={15} />{t('menu.signOut')}</button
									>
								{/if}
							</div>
						{/if}
					</div>
				</div>
			</header>

			<main id="main" tabindex="-1">
				<!-- Keyed on refreshTick and the selected site: the refresh button or a
			     site switch remounts the page, re-creating every data promise (with
			     the new ?site=) without a full browser reload. -->
				{#if mfaDeadline}
					<div class="mfa-due" role="status" data-testid="mfa-due">
						<span>{t('orgmfa.banner', { date: fmtDateTime(mfaDeadline) })}</span>
						<a class="btn btn-sm" href="/settings#two-factor">{t('orgmfa.setUpNow')}</a>
					</div>
				{/if}
				{#if controlHealth.failures > 0}
					<div class="load-error" role="alert" data-testid="load-error">
						<span>{t('gate.loadFailed')}</span>
						<button type="button" class="btn btn-sm" onclick={retryData}
							>{t('auth.tryAgain')}</button
						>
					</div>
				{/if}
				{#if siteResolved}
					{#key `${ui.refreshTick}:${ui.siteId}`}
						{@render children()}
					{/key}
				{:else}
					<div class="site-pending" aria-busy="true"></div>
				{/if}
			</main>
		</div>
	</div>

	<!-- One shared instance; opened from flag menus/pickers via flagUi. -->
	<NewFlagModal />
	<TourOverlay />
	<!-- A material change to the terms or the privacy policy: accept before using the app. -->
	{#if session.mode === 'session'}
		<ReacceptModal onsignout={signOut} />
	{/if}
{/if}

<style>
	.gate {
		min-height: 100vh;
		display: grid;
		place-items: center;
		padding: 24px;
		background: var(--bg);
	}
	.gate-card {
		max-width: 440px;
		padding: 32px;
		display: flex;
		flex-direction: column;
		gap: 12px;
		align-items: flex-start;
	}
	.gate-card h1 {
		font-size: var(--text-xl);
		letter-spacing: -0.015em;
	}
	.mfa-gate-card {
		width: min(760px, 100%);
		display: flex;
		flex-direction: column;
		gap: 16px;
	}
	.mfa-gate-card .gate-card {
		max-width: none;
	}
	.mfa-due {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		margin: 0 0 16px;
		padding: 10px 14px;
		border-radius: var(--radius);
		background: var(--warn-tint);
		color: var(--warn-text);
		font-size: var(--text-sm);
	}
	.site-pending {
		min-height: 40vh;
	}

	.load-error {
		display: flex;
		align-items: center;
		gap: 12px;
		margin: 0 0 16px;
		padding: 10px 14px;
		border-radius: var(--radius);
		background: var(--warn-tint);
		color: var(--warn-text);
		font-size: var(--text-sm);
	}
	.shell {
		display: flex;
		min-height: 100vh;
	}

	/* ------------------------------ Sidebar ------------------------------ */
	.rail {
		width: var(--rail-w);
		flex: none;
		display: flex;
		flex-direction: column;
		background: var(--bg);
		border-right: 1px solid var(--border);
		position: sticky;
		top: 0;
		height: 100vh;
	}
	.brand {
		display: flex;
		align-items: center;
		gap: 10px;
		height: var(--header-h);
		padding: 0 20px;
		text-decoration: none;
		color: var(--ink);
		flex: none;
	}
	.nav-scroll {
		flex: 1;
		overflow-y: auto;
		padding: 4px 12px 12px;
	}
	.group-label {
		margin: 14px 0 4px;
		padding: 0 10px;
		font-size: 11px;
		font-weight: 600;
		color: var(--ink-2);
	}
	ul {
		list-style: none;
		padding: 0;
		margin: 0;
		display: flex;
		flex-direction: column;
		gap: 1px;
	}
	li a {
		display: flex;
		align-items: center;
		gap: 10px;
		height: 34px;
		padding: 0 10px;
		border-radius: 9px;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
		transition:
			background var(--dur-fast) var(--ease),
			color var(--dur-fast) var(--ease);
	}
	li a :global(.icon) {
		opacity: 0.8;
	}
	.nav-label {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	li a:hover {
		background: var(--ink-soft);
		color: var(--ink);
	}
	li a.active {
		background: var(--accent-tint);
		color: var(--accent-text);
		font-weight: 600;
	}
	li a.active :global(.icon) {
		opacity: 1;
	}
	li a kbd {
		opacity: 0;
		transition: opacity var(--dur-fast) var(--ease);
	}
	li a:hover kbd,
	li a:focus-visible kbd {
		opacity: 1;
	}
	li a.active kbd {
		display: none;
	}
	li a .count {
		font-size: 11px;
		font-weight: 600;
		min-width: 20px;
		height: 20px;
		display: inline-grid;
		place-items: center;
		padding: 0 6px;
		border-radius: var(--radius-pill);
		background: var(--warn-tint);
		color: var(--warn-text);
	}
	.help-row {
		flex: none;
		display: flex;
		align-items: center;
		gap: 4px;
		padding: 10px 12px 14px;
		border-top: 1px solid var(--border);
		font-size: var(--text-xs);
	}
	.help-row a,
	.help-row button {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		height: 28px;
		padding: 0 8px;
		border-radius: 8px;
		color: var(--ink-2);
		background: none;
		border: none;
		font: inherit;
		font-size: var(--text-xs);
		font-weight: 500;
		cursor: pointer;
		text-decoration: none;
		transition:
			background var(--dur-fast) var(--ease),
			color var(--dur-fast) var(--ease);
	}
	.help-row a:hover,
	.help-row button:hover {
		color: var(--ink);
		background: var(--ink-soft);
	}

	/* ------------------------------ Top bar ------------------------------ */
	.main-col {
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
	}
	.topbar {
		position: sticky;
		top: 0;
		z-index: 30;
		flex: none;
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
		height: var(--header-h);
		padding: 0 24px 0 32px;
		background: color-mix(in srgb, var(--bg) 78%, transparent);
		backdrop-filter: blur(12px) saturate(1.2);
		-webkit-backdrop-filter: blur(12px) saturate(1.2);
		border-bottom: 1px solid var(--border);
	}
	.site-switcher {
		position: relative;
		display: flex;
		align-items: center;
	}
	.site-glyph {
		position: absolute;
		left: 11px;
		display: inline-flex;
		color: var(--accent);
		pointer-events: none;
	}
	.site-select {
		height: 34px;
		min-width: 220px;
		padding-left: 34px;
		font-weight: 500;
		background-color: var(--surface);
	}
	.topbar-end {
		display: flex;
		align-items: center;
		gap: 6px;
	}
	.org-menu {
		position: relative;
	}
	.who-btn {
		display: flex;
		align-items: center;
		gap: 10px;
		height: 38px;
		padding: 0 10px 0 4px;
		border-radius: var(--radius);
		background: none;
		border: 1px solid transparent;
		color: var(--ink);
		font: inherit;
		text-align: left;
		cursor: pointer;
		transition:
			background var(--dur-fast) var(--ease),
			border-color var(--dur-fast) var(--ease);
	}
	.who-btn:hover,
	.who-btn[aria-expanded='true'] {
		background: var(--surface);
		border-color: var(--border);
	}
	.who-btn :global(.icon) {
		color: var(--ink-2);
	}
	.avatar {
		width: 30px;
		height: 30px;
		flex: none;
		display: inline-grid;
		place-items: center;
		border-radius: 50%;
		font-size: 11px;
		font-weight: 600;
		letter-spacing: 0.02em;
		color: var(--on-accent);
		background: linear-gradient(
			135deg,
			var(--accent),
			color-mix(in srgb, var(--accent) 60%, var(--cat-3))
		);
	}
	.who {
		display: flex;
		flex-direction: column;
		min-width: 0;
		max-width: 220px;
	}
	.org {
		font-size: var(--text-sm);
		font-weight: 600;
		line-height: 1.2;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.user {
		font-size: 11px;
		line-height: 1.2;
		color: var(--ink-2);
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.user-menu {
		position: absolute;
		right: 0;
		top: calc(100% + 6px);
		min-width: 240px;
		display: flex;
		flex-direction: column;
		padding: 6px;
		z-index: 40;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: 12px;
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-md);
		animation: pop-in var(--dur-fast) var(--ease) both;
	}
	.menu-name {
		padding: 8px 10px 8px;
		margin-bottom: 4px;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-bottom: 1px solid var(--border);
	}
	.menu-lang {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		padding: 8px 10px;
		font-size: var(--text-sm);
	}
	.menu-lang-label {
		color: var(--ink-2);
	}
	.user-menu > a,
	.user-menu > button {
		display: flex;
		align-items: center;
		gap: 10px;
		text-align: left;
		height: 34px;
		padding: 0 10px;
		font: inherit;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink);
		background: none;
		border: none;
		border-radius: 8px;
		text-decoration: none;
		cursor: pointer;
	}
	.user-menu > a :global(.icon),
	.user-menu > button :global(.icon) {
		color: var(--ink-2);
	}
	.user-menu > a:hover,
	.user-menu > button:hover {
		background: var(--ink-soft);
	}
	.sign-out {
		margin-top: 4px;
		border-top: 1px solid var(--border);
		border-radius: 0 0 8px 8px !important;
	}

	main {
		outline: none;
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
	}
</style>
