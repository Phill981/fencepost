<script lang="ts">
	import { i18n } from '$lib/i18n';
	import { headLinks } from './head';

	// Title, description, canonical, hreflang alternates and OpenGraph/Twitter
	// tags (with the page's image card) for the prerendered marketing pages.
	// `path` is the unprefixed page path; the language is the page's (its URL's,
	// see $lib/marketing/lang), so /de/… is prerendered with German tags.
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

	const head = $derived(headLinks(path, i18n.locale));
</script>

<svelte:head>
	<title>{title}</title>
	<meta name="description" content={description} />
	<link rel="canonical" href={head.canonical} />
	{#each head.alternates as alt (alt.hreflang)}
		<link rel="alternate" hreflang={alt.hreflang} href={alt.href} />
	{/each}
	<meta property="og:type" content={type} />
	<meta property="og:site_name" content="Fencepost" />
	<meta property="og:title" content={ogTitle ?? title} />
	<meta property="og:description" content={description} />
	<meta property="og:url" content={head.canonical} />
	<meta property="og:locale" content={head.ogLocale} />
	<meta property="og:locale:alternate" content={head.ogLocaleAlternate} />
	<meta property="og:image" content={head.image} />
	<meta property="og:image:width" content="1200" />
	<meta property="og:image:height" content="630" />
	<meta property="og:image:alt" content={ogTitle ?? title} />
	<meta name="twitter:card" content="summary_large_image" />
	<meta name="twitter:title" content={ogTitle ?? title} />
	<meta name="twitter:description" content={description} />
	<meta name="twitter:image" content={head.image} />
</svelte:head>
