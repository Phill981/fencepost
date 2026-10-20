<script lang="ts">
	import '../../../app.css';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import Logo from '$lib/components/Logo.svelte';
	import ThemeToggle from '$lib/components/ThemeToggle.svelte';
	import { AdminError, admin, hasControlPlane } from '$lib/admin/api';
	import { adminState, reload } from '$lib/admin/state.svelte';
	import { appHref } from '$lib/hosts';
	import { i18n, LOCALE_NAME, LOCALES, setLocale, t, type MessageKey } from '$lib/i18n';
	import { fmtDateTime } from '$lib/utils/format';

	let { children } = $props();

	const NAV: { label: MessageKey; items: { href: string; label: MessageKey }[] }[] = [
		{
			label: 'admin.navNumbers',
			items: [
				{ href: '/admin', label: 'admin.navOverview' },
				{ href: '/admin/funnel', label: 'admin.navFunnel' },
				{ href: '/admin/revenue', label: 'admin.navRevenue' },
				{ href: '/admin/usage', label: 'admin.navUsage' },
				{ href: '/admin/system', label: 'admin.navSystem' }
			]
		},
		{
			label: 'admin.navPeople',
			items: [
				{ href: '/admin/users', label: 'admin.navUsers' },
				{ href: '/admin/orgs', label: 'admin.navOrgs' },
				{ href: '/admin/audit', label: 'admin.navAudit' }
			]
		},
		{
			label: 'admin.navLegal',
			items: [
				{ href: '/admin/legal', label: 'admin.navDocuments' },
				{ href: '/admin/company', label: 'admin.navCompany' },
				{ href: '/admin/broadcasts', label: 'admin.navBroadcasts' }
			]
		}
	];

	type Gate = 'loading' | 'nocontrol' | 'signin' | 'notadmin' | 'enrol' | 'stepup' | 'ok' | 'error';
	let gate: Gate = $state('loading');
	let gateError = $state('');

	const isLogin = $derived(page.url.pathname.startsWith('/admin/login'));

	async function check() {
		if (!hasControlPlane()) {
			gate = 'nocontrol';
			return;
		}
		try {
			const s = await admin.session();
			adminState.session = s;
			gate = !s.mfa_enrolled ? 'enrol' : s.mfa_fresh ? 'ok' : 'stepup';
			adminState.stepUp = false;
		} catch (e) {
			if (e instanceof AdminError && e.status === 401) {
				const next = page.url.pathname + page.url.search;
				await goto(`/admin/login?next=${encodeURIComponent(next)}`, { replaceState: true });
				return;
			}
			if (e instanceof AdminError && e.code === 'not_admin') gate = 'notadmin';
			else {
				gate = 'error';
				gateError = e instanceof Error ? e.message : '';
			}
		}
	}

	$effect(() => {
		if (!isLogin && gate === 'loading') void check();
	});
	$effect(() => {
		if (adminState.stepUp && gate === 'ok') gate = 'stepup';
	});

	let code = $state('');
	let codeError = $state('');
	let busy = $state(false);
	async function stepUp(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		codeError = '';
		try {
			await admin.stepUp(code.trim());
			code = '';
			adminState.stepUp = false;
			gate = 'loading';
			await check();
			reload();
		} catch (err) {
			codeError =
				err instanceof AdminError && err.status === 429 ? t('auth.tooMany') : t('auth.badCode');
		} finally {
			busy = false;
		}
	}

	async function signOut() {
		try {
			await admin.logout();
		} catch {
			/* signed out either way */
		}
		adminState.session = null;
		gate = 'loading';
		await goto('/admin/login', { replaceState: true });
	}

	const active = (href: string) =>
		href === '/admin'
			? page.url.pathname === '/admin' || page.url.pathname === '/admin/'
			: page.url.pathname === href || page.url.pathname.startsWith(href + '/');
</script>

<svelte:head>
	<meta name="robots" content="noindex, nofollow" />
</svelte:head>

<a class="skip-link" href="#main">{t('a11y.skipToContent')}</a>

{#if isLogin}
	<main id="main" tabindex="-1" class="auth-wrap glow-bg">
		{@render children()}
	</main>
{:else if gate !== 'ok'}
	<main id="main" tabindex="-1" class="auth-wrap glow-bg">
		<div class="panel auth-card" role={gate === 'loading' ? 'status' : undefined}>
			<Logo />
			{#if gate === 'loading'}
				<p class="muted">{t('admin.checking')}</p>
			{:else if gate === 'nocontrol'}
				<h1>{t('admin.title')}</h1>
				<p>{t('admin.noControl')}</p>
			{:else if gate === 'notadmin'}
				<h1>{t('admin.notAdminTitle')}</h1>
				<p>{t('admin.notAdminBody')}</p>
				<div class="actions">
					<button type="button" class="btn" onclick={signOut}>{t('admin.signOut')}</button>
					<a class="btn btn-ghost" href={appHref('/overview')}>{t('admin.toApp')}</a>
				</div>
			{:else if gate === 'enrol'}
				<h1>{t('admin.enrolTitle')}</h1>
				<p>{t('admin.enrolBody')}</p>
				<div class="actions">
					<a class="btn btn-primary" href={appHref('/settings#two-factor')}>{t('admin.enrolCta')}</a
					>
					<button type="button" class="btn" onclick={() => ((gate = 'loading'), check())}
						>{t('admin.enrolDone')}</button
					>
				</div>
			{:else if gate === 'stepup'}
				<h1>{t('admin.stepUpTitle')}</h1>
				<p>{t('admin.stepUpBody')}</p>
				<form onsubmit={stepUp}>
					<label class="field">
						<span>{t('auth.code')}</span>
						<input
							class="input mono"
							bind:value={code}
							autocomplete="one-time-code"
							inputmode="numeric"
							required
							minlength="6"
							maxlength="6"
						/>
					</label>
					{#if codeError}<p class="muted" role="alert">{codeError}</p>{/if}
					<div class="actions">
						<button type="submit" class="btn btn-primary" disabled={busy}
							>{t('admin.confirm')}</button
						>
						<button type="button" class="btn btn-ghost" onclick={signOut}
							>{t('admin.signOut')}</button
						>
					</div>
				</form>
			{:else}
				<h1>{t('admin.title')}</h1>
				<p role="alert">{gateError || t('common.unreachable')}</p>
				<button type="button" class="btn" onclick={() => ((gate = 'loading'), check())}
					>{t('auth.tryAgain')}</button
				>
			{/if}
		</div>
	</main>
{:else}
	<div class="shell">
		<nav class="rail" aria-label={t('admin.navLabel')}>
			<a class="brand" href="/admin" aria-label={t('admin.title')}>
				<Logo />
				<span class="brand-tag">{t('admin.brandTag')}</span>
			</a>
			<div class="nav-scroll">
				{#each NAV as group (group.label)}
					<p class="group-label">{t(group.label)}</p>
					<ul>
						{#each group.items as item (item.href)}
							<li>
								<a
									href={item.href}
									class:active={active(item.href)}
									aria-current={active(item.href) ? 'page' : undefined}>{t(item.label)}</a
								>
							</li>
						{/each}
					</ul>
				{/each}
			</div>
		</nav>
		<div class="main-col">
			<header class="topbar">
				<div class="topbar-start">
					{#if adminState.session?.test_mode}
						<span class="badge badge-warn">{t('admin.testMode')}</span>
					{/if}
					{#if adminState.session?.expires_at}
						<span class="muted small"
							>{t('admin.sessionUntil', { at: fmtDateTime(adminState.session.expires_at) })}</span
						>
					{/if}
				</div>
				<div class="topbar-end">
					<select
						class="input lang"
						aria-label={t('admin.language')}
						value={i18n.locale}
						onchange={(e) => setLocale((e.currentTarget as HTMLSelectElement).value as 'en' | 'de')}
					>
						{#each LOCALES as l (l)}<option value={l}>{LOCALE_NAME[l]}</option>{/each}
					</select>
					<ThemeToggle />
					<span class="who mono small">{adminState.session?.user.email}</span>
					<button type="button" class="btn btn-sm" onclick={signOut}>{t('admin.signOut')}</button>
				</div>
			</header>
			<main id="main" tabindex="-1" class="content">
				{#key adminState.tick}
					{@render children()}
				{/key}
			</main>
		</div>
	</div>
{/if}

<style>
	.auth-wrap {
		min-height: 100vh;
		display: grid;
		place-items: center;
		padding: 40px 24px;
	}
	:global(.auth-card) {
		width: 440px;
		max-width: 100%;
		padding: 32px;
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	:global(.auth-card h1) {
		font-size: var(--text-2xl);
		font-weight: 600;
		letter-spacing: -0.02em;
		margin: 8px 0 0;
	}
	:global(.auth-card p) {
		margin: 0;
		line-height: 1.55;
	}
	:global(.auth-card .actions) {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
		margin-top: 8px;
	}
	:global(.auth-card form) {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.shell {
		display: flex;
		min-height: 100vh;
	}
	.rail {
		width: var(--rail-w);
		flex: none;
		display: flex;
		flex-direction: column;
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
	}
	.brand-tag {
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--accent-text);
		background: var(--accent-tint);
		border-radius: var(--radius-pill);
		padding: 2px 8px;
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
		height: 34px;
		padding: 0 10px;
		border-radius: 9px;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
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
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		height: var(--header-h);
		padding: 0 24px 0 32px;
		background: color-mix(in srgb, var(--bg) 78%, transparent);
		backdrop-filter: blur(12px);
		border-bottom: 1px solid var(--border);
	}
	.topbar-start,
	.topbar-end {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.lang {
		height: 32px;
		width: auto;
	}
	.small {
		font-size: var(--text-xs);
	}
	.content {
		padding: 28px 32px 64px;
		display: flex;
		flex-direction: column;
		gap: 20px;
	}
	.content :global(.page-title) {
		font-size: var(--text-2xl);
		font-weight: 600;
		letter-spacing: -0.02em;
		margin: 0;
	}
	.content :global(.head-row) {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
		flex-wrap: wrap;
	}
	.content :global(.head-row .actions) {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
	}
	.content :global(.tiles) {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));
		gap: 16px;
	}
	.content :global(.grid-2) {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 20px;
	}
	.content :global(.grid-3) {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 20px;
	}
	.content :global(.section h2) {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0 0 12px;
	}
	.content :global(dl.kv) {
		display: grid;
		grid-template-columns: max-content 1fr;
		gap: 6px 18px;
		margin: 0;
		font-size: var(--text-sm);
	}
	.content :global(dl.kv dt) {
		color: var(--ink-2);
	}
	.content :global(dl.kv dd) {
		margin: 0;
	}
	.content :global(.note-line) {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0;
	}
</style>
