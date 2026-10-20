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
	<div class="head">{t('mkt.routeRule')}</div>
	<div class="row">
		<span class="mono route">/docs/*</span>
		<span class="action">{t('mkt.blockUnverified')}</span>
	</div>
	<div class="row">
		<span class="toggle seg" class:enforced>
			<span class="opt seg-btn" class:active={!enforced}>{t('mkt.monitor')}</span>
			<span class="opt seg-btn" class:active={enforced}>{t('mkt.enforce')}</span>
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
		padding: 14px 18px 12px;
	}
	.head {
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--ink-2);
		border-bottom: 1px solid var(--border);
		padding-bottom: 10px;
		margin-bottom: 10px;
	}
	.row {
		display: flex;
		align-items: center;
		gap: 10px;
		min-height: 32px;
		font-size: var(--text-sm);
		flex-wrap: wrap;
	}
	.route {
		font-weight: 600;
	}
	.action {
		color: var(--ink-2);
		font-size: var(--text-sm);
	}
	.toggle {
		margin: 6px 0;
	}
	.opt {
		transition:
			background 0.3s ease,
			color 0.3s ease,
			box-shadow 0.3s ease;
	}
	.verdict {
		border-top: 1px solid var(--border);
		padding-top: 10px;
		margin-top: 6px;
	}
	.n {
		font-size: var(--text-md);
		font-weight: 600;
	}
	.note {
		margin: 10px 0 0;
		font-size: var(--text-xs);
	}
</style>
