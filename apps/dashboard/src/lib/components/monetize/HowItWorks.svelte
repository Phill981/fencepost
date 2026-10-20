<script lang="ts">
	/** Explanation strip: the 402 round trip in three steps, with the real header names. */
	import type { Protocol } from '$lib/api/monetize';
	import { t } from '$lib/i18n';

	let { protocol }: { protocol: Protocol } = $props();
</script>

<section class="strip panel" aria-labelledby="ppc-how">
	<h2 id="ppc-how">{t('ppc.howTitle')}</h2>
	<ol>
		<li>
			<span class="step mono">1</span>
			<div>
				{t('ppc.how1a')} <strong>{t('ppc.verified')}</strong>
				{t('ppc.how1b')} <span class="mono">HTTP {protocol.status}</span>
				{t('ppc.with')}
				<span class="mono">{protocol.priceHeader}: {protocol.format}</span>.
			</div>
		</li>
		<li>
			<span class="step mono">2</span>
			<div>
				{t('ppc.how2a')} <span class="mono">{protocol.maxPriceHeader}</span>
				{t('ppc.how2b')}
				<span class="mono">{protocol.exactPriceHeader}</span>
				{t('ppc.how2c')}
				<span class="mono">{protocol.chargedHeader}</span>.
			</div>
		</li>
		<li>
			<span class="step mono">3</span>
			<div>
				{t('ppc.how3')}
			</div>
		</li>
	</ol>
	<p class="hint">{t('ppc.convention', { convention: protocol.convention })}</p>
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
		border: 1px solid var(--border);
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
