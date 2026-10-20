<script lang="ts">
	/**
	 * Two counter-scrolling rows of crawler-family chips, built from the real
	 * operator table. The sequence is duplicated once per row so a -50%
	 * translateX loops seamlessly; the duplicate is aria-hidden. Under
	 * prefers-reduced-motion the rows stand still and wrap instead.
	 */
	import { FAMILIES, type BotFamily, type Purpose } from '$lib/marketing/bots-data';
	import { t } from '$lib/i18n';
	import { motion } from './motion.svelte';

	const DOT: Record<Purpose, string> = {
		training: 'var(--cat-2)',
		search: 'var(--cat-3)',
		agent: 'var(--cat-1)'
	};

	const rows: BotFamily[][] = [
		FAMILIES.filter((_, i) => i % 2 === 0),
		FAMILIES.filter((_, i) => i % 2 === 1)
	];
</script>

<div class="marquee" class:paused={motion.paused} role="group" aria-label={t('mkt.marquee')}>
	{#each rows as row, r (r)}
		<div class="row" class:reverse={r === 1}>
			<div class="track">
				{#each [0, 1] as copy (copy)}
					<div class="seq" aria-hidden={copy === 1}>
						{#each row as f (f.id)}
							<span class="chip">
								<span class="dot" style:background={DOT[f.purpose]}></span>{f.name}
							</span>
						{/each}
					</div>
				{/each}
			</div>
		</div>
	{/each}
</div>

<style>
	.marquee.paused .track {
		animation-play-state: paused;
	}
	.marquee {
		position: relative;
		display: flex;
		flex-direction: column;
		gap: 10px;
		overflow: hidden;
	}
	/* Edge fades in the band's own surface, so chips dissolve at the borders. */
	.marquee::before,
	.marquee::after {
		content: '';
		position: absolute;
		top: 0;
		bottom: 0;
		width: 72px;
		z-index: 1;
		pointer-events: none;
	}
	.marquee::before {
		left: 0;
		background: linear-gradient(to right, var(--surface-2), transparent);
	}
	.marquee::after {
		right: 0;
		background: linear-gradient(to left, var(--surface-2), transparent);
	}

	.row {
		overflow: hidden;
	}
	.track {
		display: flex;
		width: max-content;
		animation: scroll 40s linear infinite;
	}
	.row.reverse .track {
		animation-direction: reverse;
		animation-duration: 46s;
	}
	.row:hover .track {
		animation-play-state: paused;
	}
	@keyframes scroll {
		from {
			transform: translateX(0);
		}
		to {
			transform: translateX(-50%);
		}
	}

	.seq {
		display: flex;
		gap: 10px;
		padding-right: 10px;
	}
	.chip {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		height: 34px;
		padding: 0 14px;
		white-space: nowrap;
		font-size: var(--text-sm);
		font-weight: 500;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-pill);
		box-shadow: var(--shadow-sm);
		color: var(--ink);
		cursor: default;
	}
	.dot {
		flex: none;
		width: 8px;
		height: 8px;
		border-radius: 50%;
	}

	@media (prefers-reduced-motion: reduce) {
		.track {
			animation: none;
			width: auto;
		}
		.seq {
			flex-wrap: wrap;
			padding-right: 0;
		}
		.seq[aria-hidden='true'] {
			display: none;
		}
		.row {
			overflow: visible;
		}
		.marquee {
			overflow: visible;
			padding: 0 var(--gutter);
		}
		.marquee::before,
		.marquee::after {
			display: none;
		}
	}
</style>
