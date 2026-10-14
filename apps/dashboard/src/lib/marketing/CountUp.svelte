<script lang="ts">
	import { onMount } from 'svelte';

	// Counts up to a value that is TRUE of the product — never invented stats.
	let {
		value,
		prefix = '',
		suffix = '',
		duration = 900
	}: { value: number; prefix?: string; suffix?: string; duration?: number } = $props();

	let el: HTMLElement;
	let display = $state(0);

	onMount(() => {
		if (
			typeof IntersectionObserver === 'undefined' ||
			window.matchMedia('(prefers-reduced-motion: reduce)').matches
		) {
			display = value;
			return;
		}
		let raf = 0;
		const run = () => {
			const t0 = performance.now();
			const tick = (now: number) => {
				const t = Math.min(1, (now - t0) / duration);
				display = value * (1 - Math.pow(1 - t, 3)); // ease-out cubic
				if (t < 1) raf = requestAnimationFrame(tick);
			};
			raf = requestAnimationFrame(tick);
		};
		const io = new IntersectionObserver(
			(entries) => {
				if (entries[0]?.isIntersecting) {
					io.disconnect();
					run();
				}
			},
			{ threshold: 0.4 }
		);
		io.observe(el);
		return () => {
			io.disconnect();
			cancelAnimationFrame(raf);
		};
	});
</script>

<span bind:this={el} class="mono">{prefix}{Math.round(display)}{suffix}</span>
