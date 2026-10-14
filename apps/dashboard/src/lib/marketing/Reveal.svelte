<script lang="ts">
	import { onMount } from 'svelte';
	import type { Snippet } from 'svelte';

	let { children, delay = 0 }: { children: Snippet; delay?: number } = $props();

	let el: HTMLElement;
	let shown = $state(false);

	onMount(() => {
		if (
			typeof IntersectionObserver === 'undefined' ||
			window.matchMedia('(prefers-reduced-motion: reduce)').matches
		) {
			shown = true;
			return;
		}
		const io = new IntersectionObserver(
			(entries) => {
				if (entries[0]?.isIntersecting) {
					shown = true;
					io.disconnect();
				}
			},
			{ threshold: 0.12, rootMargin: '0px 0px -5% 0px' }
		);
		io.observe(el);
		return () => io.disconnect();
	});
</script>

<div bind:this={el} class="reveal" class:shown style:transition-delay="{delay}ms">
	{@render children()}
</div>

<style>
	.reveal {
		opacity: 0;
		transform: translateY(12px);
		transition:
			opacity 0.5s ease,
			transform 0.5s ease;
	}
	.reveal.shown {
		opacity: 1;
		transform: none;
	}
	@media (prefers-reduced-motion: reduce) {
		.reveal {
			opacity: 1;
			transform: none;
			transition: none;
		}
	}
</style>
