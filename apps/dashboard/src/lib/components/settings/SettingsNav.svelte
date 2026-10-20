<script lang="ts" module>
	import type { MessageKey } from '$lib/i18n';

	export interface NavGroup {
		label: MessageKey;
		items: { id: string; label: MessageKey }[];
	}

	export const SETTINGS_NAV: NavGroup[] = [
		{
			label: 'acct.nav.account',
			items: [
				{ id: 'profile', label: 'acct.nav.profile' },
				{ id: 'email', label: 'acct.nav.email' },
				{ id: 'two-factor', label: 'acct.nav.security' },
				{ id: 'sessions', label: 'acct.nav.sessions' },
				{ id: 'notifications', label: 'acct.nav.notifications' },
				{ id: 'language', label: 'acct.nav.language' },
				{ id: 'your-data', label: 'acct.nav.data' }
			]
		},
		{
			label: 'acct.nav.org',
			items: [
				{ id: 'company', label: 'acct.nav.company' },
				{ id: 'organization', label: 'acct.nav.organization' },
				{ id: 'require-mfa', label: 'orgmfa.nav' },
				{ id: 'members', label: 'acct.nav.members' },
				{ id: 'sites', label: 'acct.nav.sites' },
				{ id: 'data-requests', label: 'dsr.nav' },
				{ id: 'tokens', label: 'acct.nav.tokens' },
				{ id: 'audit', label: 'acct.nav.audit' },
				{ id: 'sharing', label: 'acct.nav.sharing' }
			]
		}
	];
</script>

<script lang="ts">
	import { t } from '$lib/i18n';

	/* Settings' left nav: anchors to the sections on the same page; the one
	   in view is marked (aria-current="location"). */
	let active = $state('profile');

	$effect(() => {
		const ids = SETTINGS_NAV.flatMap((g) => g.items.map((i) => i.id));
		const visible: Record<string, true> = {};
		const observer = new IntersectionObserver(
			(entries) => {
				for (const e of entries) {
					if (e.isIntersecting) visible[e.target.id] = true;
					else delete visible[e.target.id];
				}
				const first = ids.find((id) => visible[id]);
				if (first) active = first;
			},
			{ rootMargin: '-80px 0px -55% 0px' }
		);
		const observeAll = () =>
			ids.forEach((id) => {
				const el = document.getElementById(id);
				if (el) observer.observe(el);
			});
		observeAll();
		// Sections that render after their data arrives.
		const late = setTimeout(observeAll, 800);
		if (location.hash) active = location.hash.slice(1);
		return () => {
			clearTimeout(late);
			observer.disconnect();
		};
	});
</script>

<nav class="settings-nav" aria-label={t('acct.nav.label')}>
	{#each SETTINGS_NAV as group (group.label)}
		<p class="group" id="snav-{group.label}">{t(group.label)}</p>
		<ul aria-labelledby="snav-{group.label}">
			{#each group.items as item (item.id)}
				<li>
					<a
						href="#{item.id}"
						aria-current={active === item.id ? 'location' : undefined}
						onclick={() => (active = item.id)}>{t(item.label)}</a
					>
				</li>
			{/each}
		</ul>
	{/each}
</nav>

<style>
	.settings-nav {
		position: sticky;
		top: 76px;
		align-self: start;
		display: flex;
		flex-direction: column;
		gap: 4px;
		width: 220px;
		flex: none;
		max-height: calc(100vh - 96px);
		overflow-y: auto;
		padding-bottom: 12px;
	}
	.group {
		margin: 14px 0 6px;
		padding-left: 12px;
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--ink-2);
	}
	.group:first-child {
		margin-top: 0;
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 2px;
	}
	a {
		display: block;
		padding: 6px 12px;
		border-radius: var(--radius-pill);
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
		text-decoration: none;
		transition:
			background var(--dur-fast) var(--ease),
			color var(--dur-fast) var(--ease);
	}
	a:hover {
		color: var(--ink);
		background: var(--ink-soft);
	}
	a[aria-current='location'] {
		color: var(--accent-text);
		font-weight: 600;
		background: var(--accent-tint);
	}
</style>
