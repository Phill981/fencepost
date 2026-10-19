<script lang="ts">
	import '../../app.css';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '$lib/api';
	import { auth, hasControlPlane, type AuthConfig, type Me } from '$lib/api/auth';
	import { decideGuard } from '$lib/auth/guard';
	import { session } from '$lib/auth/session.svelte';
	import { selectedSite, selectSite, switchSite } from '$lib/api/site';
	import NewFlagModal from '$lib/components/NewFlagModal.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { flags } from '$lib/flags.svelte';
	import TourOverlay from '$lib/tour/TourOverlay.svelte';
	import { autoStart, startTour, tour } from '$lib/tour/tour.svelte';
	import { i18n, LOCALE_NAME, LOCALES, setLocale, t, type MessageKey } from '$lib/i18n';
	import { focusables } from '$lib/a11y/focusTrap';
	import { tick } from 'svelte';
	import { afterNavigate } from '$app/navigation';
	import type { Site } from '$lib/types';
	import { refreshData, ui } from '$lib/ui.svelte';

	let { children } = $props();

	const NAV: { href: string; label: MessageKey; key: string }[] = [
		{ href: '/portfolio', label: 'nav.portfolio', key: 'm' },
		{ href: '/overview', label: 'nav.overview', key: 'o' },
		{ href: '/traffic', label: 'nav.traffic', key: 't' },
		{ href: '/bots', label: 'nav.bots', key: 'b' },
		{ href: '/policies', label: 'nav.policies', key: 'p' },
		{ href: '/blocked', label: 'nav.blocked', key: 'k' },
		{ href: '/visibility', label: 'nav.visibility', key: 'v' },
		{ href: '/analytics-check', label: 'nav.analyticsCheck', key: '' },
		{ href: '/monetize', label: 'nav.monetize', key: 'e' },
		{ href: '/flagged', label: 'nav.flagged', key: 'f' },
		{ href: '/install', label: 'nav.install', key: 'i' },
		{ href: '/alerts', label: 'nav.alerts', key: 'a' },
		{ href: '/billing', label: 'nav.billing', key: '' }
	];

	/* Guard: without a control plane the shell renders at once on mock data, as
	   before sign-in existed; otherwise it waits for the session check
	   ($lib/auth/guard) so no page fetches as an anonymous caller. */
	let ready = $state(!hasControlPlane());
	if (!hasControlPlane()) session.mode = 'mock';

	$effect(() => {
		if (ready) return;
		const path = page.url.pathname + page.url.search;
		(async () => {
			const config: AuthConfig | null = await auth.config().catch(() => null);
			let me: Me | null | 'error' = null;
			if (config && !config.open_dashboard) me = await auth.me().catch(() => 'error' as const);
			const result = decideGuard({ controlConfigured: true, config, me, path });
			if (result.kind === 'redirect') {
				await goto(result.to, { replaceState: true });
				return;
			}
			session.mode = result.mode;
			session.me = me && me !== 'error' ? me : null;
			ready = true;
		})();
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
		await goto('/login');
	}

	let sites: Site[] = $state([]);
	// The remembered site wins; once the site list arrives, an unknown id (other
	// account, deleted site) falls back to the first site the caller can see.
	const remembered = selectedSite();
	if (remembered) ui.siteId = remembered;
	$effect(() => {
		if (!ready) return;
		api.sites().then((s) => {
			sites = s;
			if (s.length === 0) return;
			if (!s.some((x) => x.id === ui.siteId)) switchSite(s[0].id);
			else if (!selectedSite()) selectSite(ui.siteId);
		});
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

<a class="skip-link" href="#main">{t('a11y.skipToContent')}</a>

<div class="shell">
	<nav class="rail" aria-label={t('nav.primary')}>
		<div class="site-switcher" data-tour="site-switcher">
			<span class="mark" aria-hidden="true"></span>
			<select
				class="input"
				aria-label={t('nav.site')}
				onchange={(e) => switchSite(e.currentTarget.value)}
			>
				{#each sites as s (s.id)}
					<option value={s.id} selected={s.id === ui.siteId}>{s.name}</option>
				{/each}
			</select>
		</div>

		<ul>
			{#each NAV as item (item.href)}
				<li>
					<a
						href={item.href}
						class:active={isActive(item.href)}
						aria-current={isActive(item.href) ? 'page' : undefined}
					>
						{t(item.label)}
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
			<li class="settings">
				<a
					href="/settings"
					class:active={isActive('/settings')}
					aria-current={isActive('/settings') ? 'page' : undefined}>{t('nav.settings')}</a
				>
			</li>
			<li class="help">
				<div class="help-row" role="group" aria-label={t('nav.help')}>
					<a href="/docs" target="_blank" rel="noopener"
						>{t('nav.docs')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
					>
					<button type="button" onclick={replayTour}>{t('tour.replay')}</button>
				</div>
			</li>
		</ul>

		<div class="org-menu">
			<button
				type="button"
				class="who who-btn"
				aria-haspopup="menu"
				aria-expanded={menuOpen}
				aria-controls="user-menu"
				bind:this={menuButton}
				onclick={() => (menuOpen ? closeMenu(false) : openMenu())}
			>
				<span class="sr-only">{t('menu.account')}:</span>
				<span class="org"
					>{session.me ? (session.me.orgs[0]?.name ?? t('menu.noOrg')) : 'Acme Dev'}</span
				>
				<span class="user mono">{session.me ? session.me.email : 'you@example.com'}</span>
			</button>
			{#if menuOpen}
				<div
					id="user-menu"
					class="user-menu panel"
					role="menu"
					tabindex="-1"
					aria-label={t('menu.account')}
					bind:this={menuEl}
					onkeydown={onMenuKeydown}
				>
					{#if session.me?.name}<div class="menu-name" role="none">{session.me.name}</div>{/if}
					<a role="menuitem" href="/settings" onclick={() => (menuOpen = false)}
						>{t('menu.settings')}</a
					>
					<button type="button" role="menuitem" onclick={replayTour}>{t('tour.replay')}</button>
					<div class="menu-lang" role="group" aria-label={t('menu.language')}>
						<span class="menu-lang-label" aria-hidden="true">{t('menu.language')}</span>
						<span class="lang-pair">
							{#each LOCALES as l (l)}
								<button
									type="button"
									role="menuitemradio"
									aria-checked={i18n.locale === l}
									lang={l}
									class="lang-opt"
									onclick={() => setLocale(l)}>{LOCALE_NAME[l]}</button
								>
							{/each}
						</span>
					</div>
					{#if session.me}
						<button type="button" role="menuitem" onclick={signOut}>{t('menu.signOut')}</button>
					{/if}
				</div>
			{/if}
			<ThemeToggle />
		</div>
	</nav>

	<main id="main" tabindex="-1">
		<!-- Keyed on refreshTick and the selected site: the refresh button or a
		     site switch remounts the page, re-creating every data promise (with
		     the new ?site=) without a full browser reload. -->
		{#if ready}
			{#key `${ui.refreshTick}:${ui.siteId}`}
				{@render children()}
			{/key}
		{/if}
	</main>
</div>

<!-- One shared instance; opened from flag menus/pickers via flagUi. -->
<NewFlagModal />
<TourOverlay />

<style>
	.shell {
		display: flex;
		min-height: 100vh;
	}
	.rail {
		width: var(--rail-w);
		flex: none;
		display: flex;
		flex-direction: column;
		border-right: 1px solid var(--rule);
		background: var(--bg);
		position: sticky;
		top: 0;
		height: 100vh;
	}
	.site-switcher {
		height: var(--header-h);
		flex: none;
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 0 var(--gutter);
		border-bottom: 1px solid var(--rule);
	}
	.mark {
		width: 14px;
		height: 14px;
		flex: none;
		background: var(--accent);
		border-radius: var(--radius);
	}
	.site-switcher select {
		width: 100%;
		font-family: var(--font-mono);
	}
	ul {
		list-style: none;
		padding: 8px;
		margin: 0;
		flex: 1;
	}
	li a {
		display: flex;
		align-items: center;
		justify-content: space-between;
		height: var(--row-h);
		padding: 0 8px;
		border-radius: var(--radius);
		font-size: var(--text-sm);
		color: var(--ink);
		text-decoration: none;
	}
	li a:hover {
		background: var(--bg-panel);
	}
	li a.active {
		background: var(--accent);
		color: var(--on-accent);
	}
	li a.active kbd {
		display: none;
	}
	li a .count {
		font-size: var(--text-xs);
		font-weight: 600;
		min-width: 18px;
		text-align: center;
		padding: 1px 5px;
		border-radius: 999px;
		background: var(--bg-inset);
		color: var(--ink-2);
	}
	li a.active .count {
		background: color-mix(in srgb, var(--on-accent) 25%, transparent);
		color: var(--on-accent);
	}
	li.settings {
		margin-top: 16px;
		border-top: 1px solid var(--rule);
		padding-top: 8px;
	}
	.help-row {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 6px 8px;
		font-size: var(--text-xs);
	}
	.help-row a,
	.help-row button {
		color: var(--ink-2);
		background: none;
		border: none;
		padding: 0;
		font: inherit;
		font-size: var(--text-xs);
		cursor: pointer;
		text-decoration: none;
	}
	.help-row a:hover,
	.help-row button:hover {
		color: var(--ink);
		text-decoration: underline;
	}
	.org-menu {
		position: relative;
		flex: none;
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 12px var(--gutter);
		border-top: 1px solid var(--rule);
	}
	.who {
		flex: 1;
		min-width: 0;
	}
	.who-btn {
		text-align: left;
		background: none;
		border: none;
		padding: 2px 4px;
		margin: -2px -4px;
		border-radius: var(--radius);
		color: inherit;
		font: inherit;
		cursor: pointer;
	}
	.who-btn:hover {
		background: var(--bg-panel);
	}
	.user-menu {
		position: absolute;
		left: 8px;
		right: 8px;
		bottom: calc(100% + 4px);
		display: flex;
		flex-direction: column;
		padding: 4px;
		z-index: 20;
	}
	.menu-lang {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		padding: 6px 8px;
		font-size: var(--text-sm);
	}
	.menu-lang-label {
		color: var(--ink-2);
	}
	.lang-pair {
		display: inline-flex;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		overflow: hidden;
	}
	.lang-opt {
		font: inherit;
		font-size: var(--text-xs);
		padding: 3px 8px;
		background: var(--bg-inset);
		color: var(--ink-2);
		border: none;
		cursor: pointer;
	}
	.lang-opt + .lang-opt {
		border-left: 1px solid var(--rule);
	}
	.lang-opt[aria-checked='true'] {
		background: var(--accent);
		color: var(--on-accent);
	}
	.user-menu > a,
	.user-menu > button {
		display: block;
		text-align: left;
		padding: 6px 8px;
		font: inherit;
		font-size: var(--text-sm);
		color: var(--ink);
		background: none;
		border: none;
		border-radius: var(--radius);
		text-decoration: none;
		cursor: pointer;
	}
	.user-menu > a:hover,
	.user-menu > button:hover {
		background: var(--bg-inset);
	}
	.menu-name {
		padding: 6px 8px 4px;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-bottom: 1px solid var(--rule);
		margin-bottom: 4px;
	}
	.org {
		display: block;
		font-size: var(--text-sm);
		font-weight: 600;
	}
	.user {
		display: block;
		font-size: var(--text-xs);
		color: var(--ink-2);
		overflow: hidden;
		text-overflow: ellipsis;
	}
	main {
		outline: none;
		flex: 1;
		min-width: 0;
		display: flex;
		flex-direction: column;
	}
	/* Phone width: the rail collapses to a horizontal bar above the content. */
	@media (max-width: 760px) {
		.shell {
			flex-direction: column;
		}
		.rail {
			width: 100%;
			height: auto;
			position: static;
			border-right: none;
			border-bottom: 1px solid var(--rule);
		}
		.rail ul {
			display: flex;
			flex-wrap: wrap;
			gap: 2px;
			padding: 6px 8px;
		}
		li a kbd {
			display: none;
		}
		li.settings {
			margin-top: 0;
			border-top: none;
			padding-top: 0;
		}
		.org-menu {
			display: none;
		}
	}
</style>
