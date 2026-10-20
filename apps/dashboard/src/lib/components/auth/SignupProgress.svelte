<script lang="ts">
	import { t, type MessageKey } from '$lib/i18n';

	/* Account → Company → Setup, across the sign-up pages. */
	let { current }: { current: 1 | 2 | 3 } = $props();
	const STEPS: MessageKey[] = ['reg.step.account', 'reg.step.company', 'reg.step.setup'];
</script>

<nav class="progress" aria-label={t('reg.progress')}>
	<p class="sr-only">{t('reg.stepOf', { n: current, total: STEPS.length })}</p>
	<ol>
		{#each STEPS as step, i (step)}
			{@const n = i + 1}
			{@const state = n < current ? 'done' : n === current ? 'current' : 'todo'}
			<li class={state} aria-current={state === 'current' ? 'step' : undefined}>
				<span class="dot" aria-hidden="true">
					{#if state === 'done'}
						<svg viewBox="0 0 16 16" width="12" height="12"
							><path
								d="M3.5 8.5l3 3 6-7"
								fill="none"
								stroke="currentColor"
								stroke-width="2"
								stroke-linecap="round"
								stroke-linejoin="round"
							/></svg
						>
					{:else}{n}{/if}
				</span>
				<span class="label"
					>{t(step)}{#if state === 'done'}<span class="sr-only"> ({t('onb.done')})</span>{/if}</span
				>
			</li>
		{/each}
	</ol>
</nav>

<style>
	.progress {
		margin-bottom: 28px;
	}
	ol {
		display: flex;
		align-items: center;
		gap: 0;
		list-style: none;
		margin: 0;
		padding: 0;
	}
	li {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: var(--text-sm);
		font-weight: 500;
		color: var(--ink-2);
	}
	li + li::before {
		content: '';
		width: 36px;
		height: 1px;
		margin: 0 10px;
		background: var(--border-strong);
	}
	li.done + li::before,
	li.done + li.current::before {
		background: var(--accent);
	}
	.dot {
		display: inline-grid;
		place-items: center;
		width: 22px;
		height: 22px;
		border-radius: 50%;
		font-size: var(--text-xs);
		font-weight: 600;
		font-variant-numeric: tabular-nums;
		border: 1px solid var(--border-strong);
		background: var(--surface);
	}
	.current {
		color: var(--ink);
	}
	.current .dot {
		border-color: var(--accent);
		background: var(--accent);
		color: var(--on-accent, #fff);
	}
	.done .dot {
		border-color: var(--accent);
		color: var(--accent-text);
		background: var(--accent-soft);
	}
</style>
