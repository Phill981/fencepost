<script lang="ts">
	// The brand files from fencepost-logo/ (see src/lib/brand/README.md), inlined so
	// the colours follow the theme: fence and wordmark in --ink, the passing dot in
	// --accent. Light and dark values match the package's on-cream / dark-bg variants.
	import lockupSvg from '$lib/brand/lockup.svg?raw';
	import markSvg from '$lib/brand/mark.svg?raw';

	let {
		variant = 'lockup',
		height = 24,
		label = 'Fencepost'
	}: { variant?: 'lockup' | 'mark'; height?: number; label?: string } = $props();

	function themed(svg: string): string {
		return svg
			.replace(/\swidth="[^"]*"\s*height="[^"]*"/, '')
			.replaceAll('fill="#2b2b2b"', 'class="logo-ink"')
			.replaceAll('fill="#5c6d5b"', 'class="logo-dot"');
	}

	const LOCKUP = themed(lockupSvg);
	const MARK = themed(markSvg);
</script>

<span
	class="logo"
	class:mark={variant === 'mark'}
	style:height="{height}px"
	role="img"
	aria-label={label}
>
	<!-- eslint-disable-next-line svelte/no-at-html-tags -- build-time brand SVG from src/lib/brand, no user input -->
	{@html variant === 'mark' ? MARK : LOCKUP}
</span>

<style>
	.logo {
		display: inline-flex;
		align-items: center;
		line-height: 0;
		flex: none;
	}
	.logo :global(svg) {
		height: 100%;
		width: auto;
		display: block;
	}
	.logo :global(.logo-ink) {
		fill: var(--ink);
	}
	.logo :global(.logo-dot) {
		fill: var(--accent);
	}
</style>
