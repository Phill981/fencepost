<script lang="ts">
	/**
	 * AI search/agent crawlers the current policy blocks or limits — each one
	 * keeps the site out of an AI product's answers. Render only when non-empty.
	 */
	import { blockedSentence, sourceShort, type BlockedButValuable } from '$lib/api/visibility';
	import Badge from '$lib/components/Badge.svelte';

	let { items }: { items: BlockedButValuable[] } = $props();
</script>

<section class="callout panel" aria-labelledby="bbv-title">
	<div class="head">
		<h2 id="bbv-title">Blocked but valuable</h2>
		<a href="/blocked" class="btn" style="text-decoration: none;">Review in Blocked</a>
	</div>
	<p class="lede">
		These crawlers feed AI answers. While the policy withholds them, the pages they cannot read
		cannot be cited.
	</p>
	<ul>
		{#each items as b (b.id)}
			<li>
				<Badge action={b.action} />
				<span class="sentence">{blockedSentence(b)}</span>
				<span class="src mono">{sourceShort(b.source)}</span>
			</li>
		{/each}
	</ul>
</section>

<style>
	.callout {
		padding: var(--gutter);
	}
	.head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--gutter);
	}
	.lede {
		margin: 4px 0 12px;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	ul {
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: flex;
		align-items: baseline;
		gap: 10px;
		padding: 6px 0;
		border-top: 1px solid var(--rule);
		font-size: var(--text-sm);
	}
	.sentence {
		flex: 1;
	}
	.src {
		font-size: var(--text-xs);
		color: var(--ink-2);
		white-space: nowrap;
	}
</style>
