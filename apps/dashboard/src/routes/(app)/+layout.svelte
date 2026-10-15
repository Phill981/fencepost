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
	import type { Site } from '$lib/types';
	import { refreshData, ui } from '$lib/ui.svelte';

	let { children } = $props();

	const NAV = [
		{ href: '/portfolio', label: 'Portfolio', key: 'm' },
		{ href: '/overview', label: 'Overview', key: 'o' },
		{ href: '/traffic', label: 'Traffic', key: 't' },
		{ href: '/bots', label: 'Bots', key: 'b' },
		{ href: '/policies', label: 'Policies', key: 'p' },
		{ href: '/blocked', label: 'Blocked', key: 'k' },
		{ href: '/visibility', label: 'AI visibility', key: 'v' },
		{ href: '/analytics-check', label: 'Analytics check', key: '' },
		{ href: '/monetize', label: 'Pay-per-crawl', key: 'e' },
		{ href: '/flagged', label: 'Flagged', key: 'f' },
		{ href: '/install', label: 'Install', key: 'i' },
		{ href: '/alerts', label: 'Alerts', key: 'a' },
		{ href: '/billing', label: 'Billing', key: '' }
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

	let menuOpen = $state(false);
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
		if (typing) return;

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
/>

<div class="shell">
	<nav class="rail" aria-label="Primary">
		<div class="site-switcher">
			<span class="mark" aria-hidden="true"></span>
			<select class="input" aria-label="Site" onchange={(e) => switchSite(e.currentTarget.value)}>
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
						{item.label}
						{#if item.href === '/flagged' && Object.keys(flags).length > 0}
							<span class="count">{Object.keys(flags).length}</span>
						{:else if item.key && 'motbpkvf'.includes(item.key)}
							<kbd>g {item.key}</kbd>
						{/if}
					</a>
				</li>
			{/each}
			<li class="settings">
				<a href="/settings" class:active={isActive('/settings')}>Settings</a>
			</li>
		</ul>

		<div class="org-menu">
			{#if session.me}
				<button
					type="button"
					class="who who-btn"
					aria-haspopup="menu"
					aria-expanded={menuOpen}
					onclick={() => (menuOpen = !menuOpen)}
				>
					<div class="org">{session.me.orgs[0]?.name ?? 'No organisation'}</div>
					<div class="user mono">{session.me.email}</div>
				</button>
				{#if menuOpen}
					<div class="user-menu panel" role="menu">
						{#if session.me.name}<div class="menu-name">{session.me.name}</div>{/if}
						<a role="menuitem" href="/settings" onclick={() => (menuOpen = false)}>Settings</a>
						<button type="button" role="menuitem" onclick={signOut}>Sign out</button>
					</div>
				{/if}
			{:else}
				<div class="who">
					<div class="org">Acme Dev</div>
					<div class="user mono">philh.goetz@gmail.com</div>
				</div>
			{/if}
			<ThemeToggle />
		</div>
	</nav>

	<main>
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
	.user-menu a,
	.user-menu button {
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
	.user-menu a:hover,
	.user-menu button:hover {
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
		font-size: var(--text-sm);
		font-weight: 600;
	}
	.user {
		font-size: var(--text-xs);
		color: var(--ink-2);
		overflow: hidden;
		text-overflow: ellipsis;
	}
	main {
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
