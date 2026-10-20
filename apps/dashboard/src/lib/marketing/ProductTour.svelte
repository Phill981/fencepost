<script lang="ts">
	import { appHref } from '$lib/hosts';
	import { t } from '$lib/i18n';
	import { tabKeydown } from '$lib/a11y/tabs';

	// Real screenshots of the dashboard (the sim lab's "Demo Site", 1440×900,
	// light + dark) under static/tour. Both themes are in the markup; CSS shows
	// the one matching the active scheme, and the hidden one never loads.
	type Stop =
		| 'overview'
		| 'traffic'
		| 'policies'
		| 'bots'
		| 'visibility'
		| 'benchmarks'
		| 'monetize'
		| 'portfolio';

	const STOPS: { id: Stop; w: number; h: number; href: string }[] = [
		{ id: 'overview', w: 1440, h: 900, href: '/overview' },
		{ id: 'traffic', w: 1440, h: 900, href: '/traffic' },
		{ id: 'policies', w: 1440, h: 660, href: '/policies' },
		{ id: 'bots', w: 1440, h: 600, href: '/bots' },
		{ id: 'visibility', w: 1440, h: 900, href: '/visibility' },
		{ id: 'benchmarks', w: 1440, h: 790, href: '/overview' },
		{ id: 'monetize', w: 1440, h: 790, href: '/monetize' },
		{ id: 'portfolio', w: 1440, h: 500, href: '/portfolio' }
	];
	const IDS = STOPS.map((s) => s.id);

	let current = $state<Stop>('overview');
	const stop = $derived(STOPS.find((s) => s.id === current) ?? STOPS[0]);
</script>

<div class="tour">
	<div class="tabs" role="tablist" aria-label={t('home.tour.tabs')}>
		{#each STOPS as s (s.id)}
			<button
				class="tab"
				role="tab"
				id="tour-{s.id}"
				aria-controls="tour-panel"
				aria-selected={current === s.id}
				tabindex={current === s.id ? 0 : -1}
				class:active={current === s.id}
				onclick={() => (current = s.id)}
				onkeydown={(e) => tabKeydown(e, IDS, current, (x) => (current = x), 'tour')}
				>{t(`home.tour.${s.id}.title`)}</button
			>
		{/each}
	</div>

	<div class="stop" role="tabpanel" id="tour-panel" aria-labelledby="tour-{current}">
		<div class="copy">
			<h3>{t(`home.tour.${stop.id}.title`)}</h3>
			<p>{t(`home.tour.${stop.id}.body`)}</p>
			<a class="go" href={appHref(stop.href)}>{t('home.tour.open')} &rarr;</a>
		</div>
		<figure class="frame window">
			<div class="window-bar" aria-hidden="true"><span class="dot"></span></div>
			{#key stop.id}
				<img
					class="shot shot-light"
					src="/tour/{stop.id}-light.webp"
					alt={t(`home.tour.${stop.id}.alt`)}
					width={stop.w}
					height={stop.h}
					loading="lazy"
					decoding="async"
				/>
				<img
					class="shot shot-dark"
					src="/tour/{stop.id}-dark.webp"
					alt={t(`home.tour.${stop.id}.alt`)}
					width={stop.w}
					height={stop.h}
					loading="lazy"
					decoding="async"
				/>
			{/key}
			<figcaption class="muted">{t('home.tour.caption')}</figcaption>
		</figure>
	</div>
</div>

<style>
	.tabs {
		flex-wrap: wrap;
		margin-bottom: 32px;
	}
	.stop {
		display: grid;
		grid-template-columns: 280px minmax(0, 1fr);
		gap: 40px;
		align-items: start;
	}
	h3 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0 0 10px;
	}
	.copy p {
		font-size: var(--text-md);
		line-height: 1.6;
		color: var(--ink-2);
		margin: 0 0 18px;
	}
	.go {
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent);
		text-decoration: none;
	}
	.go:hover {
		text-decoration: underline;
	}
	.frame {
		margin: 0;
		padding: 0;
		overflow: hidden;
		min-width: 0;
		animation: fade-up var(--dur) var(--ease) both;
	}
	.shot {
		display: block;
		width: 100%;
		height: auto;
	}
	.shot-dark {
		display: none;
	}
	/* Follow the scheme the way tokens.css does: OS preference unless the
	   user forced light, plus the explicit data-theme="dark" choice. */
	@media (prefers-color-scheme: dark) {
		:global(:root:not([data-theme='light'])) .shot-light {
			display: none;
		}
		:global(:root:not([data-theme='light'])) .shot-dark {
			display: block;
		}
	}
	:global(:root[data-theme='dark']) .shot-light {
		display: none;
	}
	:global(:root[data-theme='dark']) .shot-dark {
		display: block;
	}
	figcaption {
		padding: 8px 14px;
		font-size: var(--text-xs);
		border-top: 1px solid var(--border);
		background: var(--surface-2);
	}
</style>
