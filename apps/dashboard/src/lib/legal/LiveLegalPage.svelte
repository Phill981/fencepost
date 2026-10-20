<script lang="ts">
	/* A legal page as published: prerendered with the bundled text (what
	   crawlers, canonical and a dead control plane get), then swapped for the
	   latest published version once it has loaded. */
	import { onMount } from 'svelte';
	import { legalPage } from './index';
	import LegalPage from './LegalPage.svelte';
	import { fetchLegal } from './fetchLive';
	import { withDocs, type LegalSlug } from './live';
	import type { Lang, LegalDoc } from './types';

	let { slug }: { slug: LegalSlug } = $props();

	let live: Partial<Record<Lang, LegalDoc>> = $state({});
	const content = $derived(withDocs(legalPage(slug), live));

	onMount(() => {
		for (const lang of ['de', 'en'] as Lang[]) {
			void fetchLegal(slug, lang).then((r) => {
				if (r) live = { ...live, [lang]: r.doc };
			});
		}
	});
</script>

<LegalPage {content} />
