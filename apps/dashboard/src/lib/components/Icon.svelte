<script lang="ts" module>
	/* Inline 24-grid stroke icons (1.75px round caps), one path set per name;
	   no icon dependency, ~2 KB in the bundle. Decorative by default — pass a
	   `label` when the icon carries meaning on its own. */
	export type IconName =
		| 'portfolio'
		| 'overview'
		| 'traffic'
		| 'bots'
		| 'policies'
		| 'blocked'
		| 'visibility'
		| 'analytics'
		| 'monetize'
		| 'flagged'
		| 'install'
		| 'alerts'
		| 'billing'
		| 'settings'
		| 'docs'
		| 'help'
		| 'refresh'
		| 'search'
		| 'site'
		| 'chevron-down'
		| 'chevron-right'
		| 'check'
		| 'close'
		| 'copy'
		| 'external'
		| 'arrow-right'
		| 'arrow-up'
		| 'arrow-down'
		| 'plus'
		| 'sun'
		| 'moon'
		| 'auto'
		| 'play'
		| 'pause'
		| 'logout'
		| 'user'
		| 'key'
		| 'globe'
		| 'shield'
		| 'zap';

	const PATHS: Record<IconName, string> = {
		portfolio: 'M3 7h18M3 12h18M3 17h18M7 3v4M7 10v4M7 17v4',
		overview: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
		traffic: 'M3 6h18M3 12h12M3 18h7',
		bots: 'M12 3v3M8 8h8a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3v-6a3 3 0 0 1 3-3zM9 13h.01M15 13h.01M2 13h3M19 13h3',
		policies:
			'M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2M9 3h6v4H9zM9 12l2 2 4-4',
		blocked: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM5.6 5.6l12.8 12.8',
		visibility:
			'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z',
		analytics: 'M4 19h16M6 15l4-5 4 3 5-7M19 6h-4M19 6v4',
		monetize:
			'M12 2v20M17 6.5A4 4 0 0 0 13 4h-2.5a3.5 3.5 0 0 0 0 7h3a3.5 3.5 0 0 1 0 7H11a4 4 0 0 1-4-2.5',
		flagged: 'M5 21V4M5 4h12l-2 4 2 4H5',
		install: 'M12 3v12M7 10l5 5 5-5M4 21h16',
		alerts: 'M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 21h4',
		billing: 'M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10h18M7 15h3',
		settings:
			'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
		docs: 'M4 4h11a3 3 0 0 1 3 3v13H7a3 3 0 0 1-3-3zM4 17a3 3 0 0 1 3-3h11M8 8h6',
		help: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.5V14M12 17h.01',
		refresh: 'M21 4v6h-6M3 20v-6h6M20.5 10A8 8 0 0 0 6.3 6.3L3 10M3.5 14a8 8 0 0 0 14.2 3.7L21 14',
		search: 'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4-4',
		site: 'M4 4h16v16H4zM4 9h16M9 9v11',
		'chevron-down': 'm6 9 6 6 6-6',
		'chevron-right': 'm9 6 6 6-6 6',
		check: 'm5 12 4 4L19 6',
		close: 'M6 6l12 12M18 6 6 18',
		copy: 'M9 9h10v10H9zM5 15V5h10',
		external: 'M14 4h6v6M20 4l-9 9M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5',
		'arrow-right': 'M4 12h16M13 5l7 7-7 7',
		'arrow-up': 'M12 20V4M5 11l7-7 7 7',
		'arrow-down': 'M12 4v16M5 13l7 7 7-7',
		plus: 'M12 5v14M5 12h14',
		sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
		moon: 'M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z',
		auto: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 3v18',
		play: 'M7 5v14l11-7z',
		pause: 'M8 5v14M16 5v14',
		logout: 'M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 8l5 4-5 4M20 12H9',
		user: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
		key: 'M14 3a7 7 0 0 0-6.6 9.3L3 16.7V21h4.3l4.4-4.4A7 7 0 1 0 14 3zM16 8h.01',
		globe: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18',
		shield: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4',
		zap: 'M13 2 4 14h7l-1 8 9-12h-7z'
	};
</script>

<script lang="ts">
	let {
		name,
		size = 18,
		label,
		stroke = 1.75
	}: { name: IconName; size?: number; label?: string; stroke?: number } = $props();
</script>

<svg
	class="icon"
	width={size}
	height={size}
	viewBox="0 0 24 24"
	fill="none"
	stroke="currentColor"
	stroke-width={stroke}
	stroke-linecap="round"
	stroke-linejoin="round"
	aria-hidden={label ? undefined : 'true'}
	role={label ? 'img' : undefined}
	aria-label={label}
>
	<path d={PATHS[name]} />
</svg>

<style>
	.icon {
		display: inline-block;
		flex: none;
		vertical-align: middle;
	}
</style>
