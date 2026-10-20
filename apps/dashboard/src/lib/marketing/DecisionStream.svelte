<script lang="ts">
	import { onMount } from 'svelte';
	import { fly } from 'svelte/transition';
	import { t } from '$lib/i18n';
	import { FAMILIES, RAW_TOOLS, SEARCH_ENGINES } from './bots-data';
	import { MOTION_EVENT, motion } from './motion.svelte';

	// The hero's "live-looking" decision stream: one row per request, with the
	// family, the layer that answered, the score and the verdict — the same
	// columns the Traffic screen shows. Families come from the real operator
	// table; routes, scores and verdicts are PLAUSIBLE illustrations under the
	// default policy (AI training blocked on /blog and /docs, search allowed,
	// unverified automation limited). Labeled as such, never live data.
	type Verdict = 'allowed' | 'blocked' | 'limited';
	type Layer = 'fastpath' | 'identity' | 'network' | 'behaviour' | 'ja4' | 'reputation';

	interface Entry {
		family: string;
		route: string;
		layer: Layer;
		score: number;
		verdict: Verdict;
	}

	const fam = (id: string) => FAMILIES.find((f) => f.id === id)?.name ?? id;
	const search = (id: string) => SEARCH_ENGINES.find((s) => s.id === id)?.name ?? id;
	const raw = (id: string) => RAW_TOOLS.find((r) => r.id === id)?.name ?? id;

	const POOL: Entry[] = [
		{
			family: fam('openai:gptbot'),
			route: '/blog/how-we-ship',
			layer: 'fastpath',
			score: 90,
			verdict: 'blocked'
		},
		{
			family: fam('anthropic:claudebot'),
			route: '/docs/api',
			layer: 'identity',
			score: 75,
			verdict: 'blocked'
		},
		{
			family: search('google:googlebot'),
			route: '/sitemap.xml',
			layer: 'identity',
			score: 90,
			verdict: 'allowed'
		},
		{
			family: fam('bytedance:bytespider'),
			route: '/products/412',
			layer: 'identity',
			score: 75,
			verdict: 'blocked'
		},
		{
			family: fam('perplexity:perplexitybot'),
			route: '/pricing',
			layer: 'fastpath',
			score: 90,
			verdict: 'allowed'
		},
		{
			family: raw('raw:python-requests'),
			route: '/api/search?q=*',
			layer: 'fastpath',
			score: 85,
			verdict: 'limited'
		},
		{
			family: 'unknown',
			route: '/catalog?page=14',
			layer: 'behaviour',
			score: 65,
			verdict: 'limited'
		},
		{
			family: `spoofed:${fam('openai:gptbot')}`,
			route: '/blog/rss.xml',
			layer: 'identity',
			score: 95,
			verdict: 'blocked'
		},
		{
			family: fam('openai:chatgpt-user'),
			route: '/docs/quickstart',
			layer: 'identity',
			score: 90,
			verdict: 'allowed'
		},
		{ family: 'human', route: '/pricing', layer: 'network', score: 3, verdict: 'allowed' },
		{
			family: search('microsoft:bingbot'),
			route: '/docs/changelog',
			layer: 'identity',
			score: 90,
			verdict: 'allowed'
		},
		{
			family: raw('raw:scrapy'),
			route: '/catalog?page=3',
			layer: 'fastpath',
			score: 85,
			verdict: 'limited'
		},
		{
			family: fam('commoncrawl:ccbot'),
			route: '/blog/rss.xml',
			layer: 'fastpath',
			score: 90,
			verdict: 'blocked'
		},
		{ family: 'unknown', route: '/products/88', layer: 'ja4', score: 100, verdict: 'limited' },
		{
			family: 'unknown',
			route: '/catalog?page=9',
			layer: 'reputation',
			score: 70,
			verdict: 'limited'
		},
		{ family: 'human', route: '/blog/how-we-ship', layer: 'network', score: 0, verdict: 'allowed' },
		{
			family: fam('meta:meta-externalagent'),
			route: '/about',
			layer: 'identity',
			score: 90,
			verdict: 'blocked'
		},
		{
			family: fam('amazon:amazonbot'),
			route: '/docs/api',
			layer: 'fastpath',
			score: 90,
			verdict: 'blocked'
		}
	];

	interface Row extends Entry {
		id: number;
		time: string;
	}

	const BADGE: Record<Verdict, string> = {
		allowed: 'badge-allow',
		blocked: 'badge-block',
		limited: 'badge-warn'
	};

	const MAX_ROWS = 8;
	let nextId = 0;
	let poolIdx = Math.floor(Math.random() * POOL.length);

	const stamp = (offsetMs = 0) => new Date(Date.now() - offsetMs).toTimeString().slice(0, 8);
	const makeRow = (offsetMs = 0): Row => {
		poolIdx = (poolIdx + 1 + Math.floor(Math.random() * 3)) % POOL.length;
		return { id: nextId++, time: stamp(offsetMs), ...POOL[poolIdx] };
	};

	let rows = $state<Row[]>(
		Array.from({ length: MAX_ROWS }, (_, i) => makeRow((MAX_ROWS - i) * 1300)).reverse()
	);
	let animate = $state(false);
	let el: HTMLElement;

	onMount(() => {
		if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
		animate = true;
		let timer: ReturnType<typeof setInterval> | undefined;
		let onscreen = false;
		const start = () => {
			if (timer || motion.paused) return;
			timer = setInterval(() => {
				rows = [makeRow(), ...rows].slice(0, MAX_ROWS);
			}, 1300);
		};
		const stop = () => {
			if (timer) clearInterval(timer);
			timer = undefined;
		};
		const io = new IntersectionObserver(
			(entries) => {
				onscreen = !!entries[0]?.isIntersecting;
				if (onscreen && !document.hidden) start();
				else stop();
			},
			{ threshold: 0.1 }
		);
		io.observe(el);
		const onVisibility = () => (document.hidden ? stop() : undefined);
		const onMotion = () => (motion.paused ? stop() : onscreen && start());
		document.addEventListener('visibilitychange', onVisibility);
		window.addEventListener(MOTION_EVENT, onMotion);
		return () => {
			stop();
			io.disconnect();
			document.removeEventListener('visibilitychange', onVisibility);
			window.removeEventListener(MOTION_EVENT, onMotion);
		};
	});
</script>

<div bind:this={el} class="stream window" role="group" aria-label={t('mkt.feedLabel')}>
	<div class="window-bar" aria-hidden="true"><span class="dot"></span></div>
	<div class="head" aria-hidden="true">
		<span class="c-time">{t('home.stream.time')}</span>
		<span class="c-fam">{t('home.stream.family')}</span>
		<span class="c-route">{t('home.stream.route')}</span>
		<span class="c-layer">{t('home.stream.layer')}</span>
		<span class="c-score">{t('home.stream.score')}</span>
		<span class="c-verdict">{t('mkt.verdicts')}</span>
	</div>
	<ul>
		{#each rows as row (row.id)}
			<li in:fly={animate ? { y: -10, duration: 250 } : { duration: 0 }}>
				<span class="mono c-time">{row.time}</span>
				<span class="mono c-fam" class:spoofed={row.family.startsWith('spoofed:')}
					>{row.family}</span
				>
				<span class="mono c-route">{row.route}</span>
				<span class="mono c-layer">{t(`home.stream.layer.${row.layer}`)}</span>
				<span class="mono c-score">{row.score}</span>
				<span class="c-verdict"
					><span class="badge {BADGE[row.verdict]}">{t(`mkt.${row.verdict}`)}</span></span
				>
			</li>
		{/each}
	</ul>
	<p class="muted note">{t('mkt.illustration')}</p>
</div>

<style>
	.stream {
		overflow: hidden;
	}
	.head,
	li {
		display: grid;
		grid-template-columns: 8ch minmax(0, 1.3fr) minmax(0, 1.5fr) 8ch 4ch auto;
		gap: 12px;
		align-items: center;
		padding: 0 18px;
	}
	.head {
		height: 36px;
		font-size: var(--text-xs);
		font-weight: 500;
		color: var(--ink-2);
		border-bottom: 1px solid var(--border);
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		height: 42px;
		border-bottom: 1px solid var(--border);
		font-size: var(--text-xs);
		white-space: nowrap;
	}
	li .mono {
		font-size: var(--text-xs);
	}
	li:last-of-type {
		border-bottom: none;
	}
	li > span {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.c-time,
	.c-layer,
	.c-route {
		color: var(--ink-2);
	}
	.c-fam {
		font-weight: 500;
	}
	.c-score {
		text-align: right;
	}
	.head .c-score {
		text-align: right;
	}
	.spoofed {
		color: var(--block);
	}
	.note {
		margin: 0;
		padding: 8px 18px 10px;
		font-size: var(--text-xs);
		border-top: 1px solid var(--border);
		background: var(--surface-2);
	}
	/* Below the wide desktop measure the layer column gives its room to the
	   route and the verdict badge (still a desktop layout, not a phone one). */
	@media (max-width: 1200px) {
		.head,
		li {
			grid-template-columns: 8ch minmax(0, 1.3fr) minmax(0, 1.5fr) 4ch auto;
		}
		.c-layer {
			display: none;
		}
	}
</style>
