<script lang="ts">
	/** Explanation strip: the 402 round trip in three steps, with the real header names. */
	import type { Protocol } from '$lib/api/monetize';

	let { protocol }: { protocol: Protocol } = $props();
</script>

<section class="strip panel" aria-labelledby="ppc-how">
	<h2 id="ppc-how">How pay-per-crawl works</h2>
	<ol>
		<li>
			<span class="step mono">1</span>
			<div>
				A <strong>verified</strong> AI crawler (published IP range or Web Bot Auth signature) hits a
				route you price. It gets <span class="mono">HTTP {protocol.status}</span> with
				<span class="mono">{protocol.priceHeader}: {protocol.format}</span>.
			</div>
		</li>
		<li>
			<span class="step mono">2</span>
			<div>
				It retries with <span class="mono">{protocol.maxPriceHeader}</span> at or above the price
				(or
				<span class="mono">{protocol.exactPriceHeader}</span> equal to it) and gets the page plus
				<span class="mono">{protocol.chargedHeader}</span>.
			</div>
		</li>
		<li>
			<span class="step mono">3</span>
			<div>
				The request lands in the ledger below. Unverified or spoofed crawlers are never billed —
				they get your fallback action. Search engines are never charged.
			</div>
		</li>
	</ol>
	<p class="hint">Header convention: {protocol.convention}.</p>
</section>

<style>
	.strip {
		padding: var(--gutter);
	}
	h2 {
		margin-bottom: 8px;
	}
	ol {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
		gap: 12px;
	}
	li {
		display: flex;
		gap: 10px;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.step {
		flex: none;
		width: 20px;
		height: 20px;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		border: 1px solid var(--rule);
		border-radius: var(--radius);
		font-size: var(--text-xs);
		color: var(--ink);
	}
	strong {
		color: var(--ink);
	}
	.hint {
		margin: 10px 0 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
</style>
