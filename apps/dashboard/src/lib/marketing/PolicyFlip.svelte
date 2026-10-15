<script lang="ts">
	import { onMount } from 'svelte';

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
		const start = () => {
			if (timer) return;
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
			(entries) => (entries[0]?.isIntersecting && !document.hidden ? start() : stop()),
			{ threshold: 0.1 }
		);
		io.observe(el);
		const onVisibility = () => (document.hidden ? stop() : undefined);
		document.addEventListener('visibilitychange', onVisibility);
		return () => {
			stop();
			io.disconnect();
			document.removeEventListener('visibilitychange', onVisibility);
		};
	});
</script>

<div bind:this={el} class="flip panel">
	<div class="head mono">route rule</div>
	<div class="row">
		<span class="mono route">/docs/*</span>
		<span class="mono action">block · unverified AI crawlers</span>
	</div>
	<div class="row">
		<span class="toggle mono" class:enforced>
			<span class="opt" class:on={!enforced}>monitor</span>
			<span class="opt" class:on={enforced}>enforce</span>
		</span>
	</div>
	<div class="row verdict">
		{#if enforced}
			<span class="badge badge-block">blocked</span>
			<span class="mono n">{count.toLocaleString('en-US')}</span>
			<span class="muted">requests this month</span>
		{:else}
			<span class="badge monitor">monitor</span>
			<span class="would-have">would have blocked</span>
			<span class="mono n">{count.toLocaleString('en-US')}</span>
		{/if}
	</div>
	<p class="muted note">Illustration — not live data</p>
</div>

<style>
	.flip {
		padding: 10px 12px 8px;
	}
	.head {
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-bottom: 1px solid var(--rule);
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
		border: 1px solid var(--rule);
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
		border-top: 1px solid var(--rule);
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
