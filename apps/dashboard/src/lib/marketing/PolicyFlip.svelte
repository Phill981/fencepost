<script lang="ts">
	import { onMount } from 'svelte';
	import { t } from '$lib/i18n';
	import { fmtInt } from '$lib/utils/format';
	import { MOTION_EVENT, motion } from './motion.svelte';

	// A small mock of a route rule flipping monitor → enforce. Illustration only.
	let enforced = $state(false);
	let count = $state(1184);

	let el: HTMLElement;

	onMount(() => {
		if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
			enforced = true;
			return;
		}
		let timer: ReturnType<typeof setInterval> | undefined;
		let onscreen = false;
		const start = () => {
			if (timer || motion.paused) return;
			timer = setInterval(() => {
				enforced = !enforced;
				count += 7 + Math.floor(Math.random() * 30);
			}, 3200);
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

<div bind:this={el} class="flip panel">
	<div class="head mono">{t('mkt.routeRule')}</div>
	<div class="row">
		<span class="mono route">/docs/*</span>
		<span class="mono action">{t('mkt.blockUnverified')}</span>
	</div>
	<div class="row">
		<span class="toggle mono" class:enforced>
			<span class="opt" class:on={!enforced}>{t('mkt.monitor')}</span>
			<span class="opt" class:on={enforced}>{t('mkt.enforce')}</span>
		</span>
	</div>
	<div class="row verdict">
		{#if enforced}
			<span class="badge badge-block">{t('mkt.blocked')}</span>
			<span class="mono n">{fmtInt(count)}</span>
			<span class="muted">{t('mkt.thisMonth')}</span>
		{:else}
			<span class="badge monitor">{t('mkt.monitor')}</span>
			<span class="would-have">{t('mkt.wouldHave')}</span>
			<span class="mono n">{fmtInt(count)}</span>
		{/if}
	</div>
	<p class="muted note">{t('mkt.illustration')}</p>
</div>

<style>
	.flip {
		padding: 10px 12px 8px;
	}
	.head {
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-bottom: 1px solid var(--border);
		padding-bottom: 6px;
		margin-bottom: 8px;
	}
	.row {
		display: flex;
		align-items: center;
		gap: 10px;
		min-height: 28px;
		font-size: var(--text-sm);
		flex-wrap: wrap;
	}
	.route {
		font-weight: 600;
	}
	.action {
		color: var(--ink-2);
		font-size: var(--text-xs);
	}
	.toggle {
		display: inline-flex;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		overflow: hidden;
		margin: 4px 0;
	}
	.opt {
		padding: 2px 10px;
		font-size: var(--text-xs);
		color: var(--ink-2);
		background: var(--bg-inset);
		transition:
			background 0.3s ease,
			color 0.3s ease;
	}
	.opt.on {
		background: var(--accent);
		color: var(--on-accent);
	}
	.verdict {
		border-top: 1px solid var(--border);
		padding-top: 8px;
		margin-top: 4px;
	}
	.n {
		font-size: var(--text-sm);
	}
	.note {
		margin: 8px 0 0;
	}
</style>
