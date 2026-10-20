<script lang="ts">
	import { i18n } from '$lib/i18n';
	import { absoluteUrl } from './site';

	// Title, description, canonical and OpenGraph/Twitter tags for the
	// prerendered marketing pages. The server renders English; the client
	// re-renders the same tags in the visitor's language on hydration.
	let {
		title,
		description,
		path,
		type = 'website',
		ogTitle
	}: {
		title: string;
		description: string;
		path: string;
		type?: 'website' | 'article';
		ogTitle?: string;
	} = $props();

	const url = $derived(absoluteUrl(path));
</script>

<svelte:head>
	<title>{title}</title>
	<meta name="description" content={description} />
	<link rel="canonical" href={url} />
	<meta property="og:type" content={type} />
	<meta property="og:site_name" content="Fencepost" />
	<meta property="og:title" content={ogTitle ?? title} />
	<meta property="og:description" content={description} />
	<meta property="og:url" content={url} />
	<meta property="og:locale" content={i18n.locale === 'de' ? 'de_AT' : 'en_GB'} />
	<meta name="twitter:card" content="summary" />
	<meta name="twitter:title" content={ogTitle ?? title} />
	<meta name="twitter:description" content={description} />
</svelte:head>
