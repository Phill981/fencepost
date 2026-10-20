<script lang="ts">
	import { onMount } from 'svelte';
	import { fly } from 'svelte/transition';
	import { t } from '$lib/i18n';
	import { MOTION_EVENT, motion } from './motion.svelte';

	// A ticking stream of PLAUSIBLE verdict rows. Clearly labeled an
	// illustration — it never pretends to be live data or real metrics.
	type Verdict = 'allowed' | 'blocked' | 'limited';

	interface PoolEntry {
		bot: string;
		route: string;
		verdict: Verdict;
	}

	const POOL: PoolEntry[] = [
		{ bot: 'GPTBot', route: '/blog/how-we-ship', verdict: 'blocked' },
		{ bot: 'ClaudeBot', route: '/docs/api', verdict: 'blocked' },
		{ bot: 'Bytespider', route: '/products/412', verdict: 'blocked' },
		{ bot: 'CCBot', route: '/blog/rss.xml', verdict: 'blocked' },
		{ bot: 'PerplexityBot', route: '/pricing', verdict: 'allowed' },
		{ bot: 'Googlebot', route: '/sitemap.xml', verdict: 'allowed' },
		{ bot: 'Bingbot', route: '/docs/changelog', verdict: 'allowed' },
		{ bot: 'Amazonbot', route: '/about', verdict: 'allowed' },
		{ bot: 'Meta-ExternalAgent', route: '/catalog?page=3', verdict: 'limited' },
		{ bot: 'python-requests', route: '/api/search?q=*', verdict: 'limited' },
		{ bot: 'Scrapy', route: '/catalog?page=14', verdict: 'limited' },
		{ bot: 'ChatGPT-User', route: '/docs/quickstart', verdict: 'allowed' }
	];

	interface Row extends PoolEntry {
		id: number;
		time: string;
	}

	const BADGE: Record<Verdict, string> = {
		allowed: 'badge-allow',
		blocked: 'badge-block',
		limited: 'badge-warn'
	};

	const MAX_ROWS = 6;
	let nextId = 0;
	let poolIdx = Math.floor(Math.random() * POOL.length);

	const stamp = (offsetMs = 0) => new Date(Date.now() - offsetMs).toTimeString().slice(0, 8);

	const makeRow = (offsetMs = 0): Row => {
		poolIdx = (poolIdx + 1 + Math.floor(Math.random() * 3)) % POOL.length;
		return { id: nextId++, time: stamp(offsetMs), ...POOL[poolIdx] };
	};

	let rows = $state<Row[]>(
		Array.from({ length: MAX_ROWS }, (_, i) => makeRow((MAX_ROWS - i) * 1500)).reverse()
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
			}, 1500);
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

<div bind:this={el} class="feed panel" role="group" aria-label={t('mkt.feedLabel')}>
	<div class="head" aria-hidden="true">{t('mkt.verdicts')}</div>
	<ul>
		{#each rows as row (row.id)}
			<li in:fly={animate ? { y: -10, duration: 250 } : { duration: 0 }}>
				<span class="mono time">{row.time}</span>
				<span class="mono bot">{row.bot}</span>
				<span class="mono route">{row.route}</span>
				<span class="badge {BADGE[row.verdict]}">{t(`mkt.${row.verdict}`)}</span>
			</li>
		{/each}
	</ul>
	<p class="muted note">{t('mkt.illustration')}</p>
</div>

<style>
	.feed {
		padding: 14px 18px 12px;
		overflow: hidden;
	}
	.head {
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--ink-2);
		border-bottom: 1px solid var(--border);
		padding-bottom: 10px;
		margin-bottom: 2px;
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: flex;
		align-items: center;
		gap: 10px;
		height: var(--row-h);
		border-bottom: 1px solid var(--border);
		font-size: var(--text-sm);
		white-space: nowrap;
		overflow: hidden;
	}
	li:last-of-type {
		border-bottom: none;
	}
	.time {
		color: var(--ink-2);
		font-size: var(--text-xs);
	}
	.bot {
		min-width: 11ch;
		font-weight: 500;
	}
	.route {
		color: var(--ink-2);
		flex: 1;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.note {
		margin: 10px 0 0;
		font-size: var(--text-xs);
	}
	@media (max-width: 440px) {
		.route {
			display: none;
		}
	}
</style>
