<script lang="ts">
	import Logo from '$lib/components/Logo.svelte';
	import { t, type MessageKey } from '$lib/i18n';

	let { variant }: { variant: 'signin' | 'signup' | 'company' | 'setup' } = $props();

	/* Illustration only (labelled as such): the columns the Traffic screen
	   shows, under the default policy. Never live data. */
	const STREAM: { who: string; route: string; verdict: 'block' | 'allow' | 'limit' }[] = [
		{ who: 'GPTBot', route: '/blog/how-we-ship', verdict: 'block' },
		{ who: 'Googlebot', route: '/sitemap.xml', verdict: 'allow' },
		{ who: 'python-requests', route: '/api/search', verdict: 'limit' },
		{ who: 'ClaudeBot', route: '/docs/api', verdict: 'block' },
		{ who: '', route: '/pricing', verdict: 'allow' }
	];
	const BADGE = { block: 'badge-block', allow: 'badge-allow', limit: 'badge-warn' } as const;
	const VERDICT: Record<'block' | 'allow' | 'limit', MessageKey> = {
		block: 'action.block',
		allow: 'action.allow',
		limit: 'action.limit'
	};

	const POINTS: Record<typeof variant, { title: MessageKey; items: MessageKey[] }> = {
		signin: { title: 'panel.streamTitle', items: ['panel.point1', 'panel.point2', 'panel.point3'] },
		signup: { title: 'panel.streamTitle', items: ['panel.point1', 'panel.point2', 'panel.point3'] },
		company: { title: 'panel.whyTitle', items: ['panel.why1', 'panel.why2', 'panel.why3'] },
		setup: { title: 'panel.setupTitle', items: ['panel.setup1', 'panel.setup2', 'panel.setup3'] }
	};
	const points = $derived(POINTS[variant]);
</script>

<aside class="auth-panel" aria-label={t('panel.label')}>
	<Logo height={22} label="Fencepost" />
	<h2>{t(points.title)}</h2>
	{#if variant === 'signin' || variant === 'signup'}
		<figure class="stream">
			<ul>
				{#each STREAM as row, i (i)}
					<li>
						<span class="who mono">{row.who || t('panel.human')}</span>
						<span class="route mono">{row.route}</span>
						<span class="badge {BADGE[row.verdict]}">{t(VERDICT[row.verdict])}</span>
					</li>
				{/each}
			</ul>
			<figcaption>{t('panel.streamCaption')}</figcaption>
		</figure>
	{/if}
	<ul class="points">
		{#each points.items as item (item)}
			<li>
				<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"
					><path
						d="M3.5 8.5l3 3 6-7"
						fill="none"
						stroke="currentColor"
						stroke-width="1.8"
						stroke-linecap="round"
						stroke-linejoin="round"
					/></svg
				>
				<span>{t(item)}</span>
			</li>
		{/each}
	</ul>
</aside>

<style>
	.auth-panel {
		position: sticky;
		top: 24px;
		display: flex;
		flex-direction: column;
		gap: 18px;
		padding: 28px;
		border-radius: var(--radius-xl);
		background: var(--bg-panel);
		border: 1px solid var(--border);
	}
	h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		letter-spacing: -0.015em;
		line-height: 1.35;
	}
	.stream {
		margin: 0;
		padding: 12px;
		border-radius: var(--radius-lg);
		background: var(--surface);
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-sm);
	}
	.stream ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	.stream li {
		display: grid;
		grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr) auto;
		gap: 10px;
		align-items: center;
		height: 34px;
		font-size: var(--text-xs);
		border-bottom: 1px solid var(--border);
	}
	.stream li:last-child {
		border-bottom: none;
	}
	.who,
	.route {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.route {
		color: var(--ink-2);
	}
	figcaption {
		margin-top: 8px;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.points {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.points li {
		display: flex;
		gap: 10px;
		font-size: var(--text-sm);
		line-height: 1.5;
		color: var(--ink-2);
	}
	.points svg {
		flex: none;
		margin-top: 3px;
		color: var(--accent-text);
	}
</style>
