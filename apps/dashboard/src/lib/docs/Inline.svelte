<script lang="ts">
	import { parseInline } from './inline';

	let { text }: { text: string } = $props();
	const segments = $derived(parseInline(text));
</script>

{#each segments as seg, i (i)}{#if seg.kind === 'code'}<code>{seg.text}</code
		>{:else if seg.kind === 'bold'}<strong>{seg.text}</strong>{:else if seg.kind === 'link'}<a
			href={seg.href}>{seg.text}</a
		>{:else}{seg.text}{/if}{/each}
