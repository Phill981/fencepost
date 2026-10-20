<script lang="ts">
	/**
	 * Org-level opt-in to benchmarks + recommendations (give-to-get: only orgs
	 * that share can see). Spells out exactly what is and is never shared —
	 * the lists come from the control plane so copy and behaviour agree.
	 */
	import { consentApi, type Consent } from '$lib/api/benchmarks';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import { t } from '$lib/i18n';

	let consent: Consent | null = $state(null);
	let busy = $state(false);
	let error = $state('');
	let confirming = $state(false);

	$effect(() => {
		consentApi
			.get()
			.then((c) => (consent = c))
			.catch(() => (error = t('bench.loadFailed')));
	});

	async function set(value: boolean) {
		busy = true;
		error = '';
		confirming = false;
		try {
			consent = await consentApi.set(value);
		} catch {
			error = t('bench.changeFailed');
		} finally {
			busy = false;
		}
	}
</script>

<section class="panel section" id="benchmarks">
	<h2>
		{t('bench.consentTitle')}
		{#if consent?.demo}<span class="demo mono">{t('bench.demo')}</span>{/if}
	</h2>
	{#if consent === null}
		<p class="muted" role="status">{error || t('common.loading')}</p>
	{:else}
		<p class="lead">
			{t('bench.lead')}
		</p>
		<div class="cols">
			<div>
				<h3>{t('bench.shared')}</h3>
				<ul>
					{#each consent.shared as item (item)}<li>{item}</li>{/each}
				</ul>
			</div>
			<div>
				<h3>{t('bench.neverShared')}</h3>
				<ul>
					{#each consent.neverShared as item (item)}<li>{item}</li>{/each}
				</ul>
			</div>
		</div>
		<p class="muted small">
			{t('bench.minimum', { sites: consent.minSites, orgs: consent.minOrgs })}
		</p>
		<div class="toggle">
			<span class="mono state" data-state={consent.shareBenchmarks ? 'on' : 'off'}>
				{consent.shareBenchmarks ? t('bench.sharingOn') : t('bench.sharingOff')}
			</span>
			{#if consent.shareBenchmarks}
				<button class="btn" disabled={busy} onclick={() => (confirming = true)}
					>{t('bench.stopSharingEllipsis')}</button
				>
			{:else}
				<button class="btn btn-primary" disabled={busy} onclick={() => set(true)}
					>{t('bench.share')}</button
				>
			{/if}
		</div>
		{#if confirming}
			<ConfirmLine
				summary={t('bench.stopSummary')}
				confirmLabel={t('bench.stopSharing')}
				danger
				onconfirm={() => set(false)}
				oncancel={() => (confirming = false)}
			/>
		{/if}
		{#if error}<p class="err small" role="alert">{error}</p>{/if}
	{/if}
</section>

<style>
	.section h2 {
		margin-bottom: 12px;
		display: flex;
		align-items: center;
		gap: 8px;
	}
	h3 {
		font-size: var(--text-sm);
		font-weight: 600;
		margin-bottom: 4px;
	}
	.lead {
		font-size: var(--text-sm);
		margin-bottom: 10px;
		max-width: 72ch;
	}
	.cols {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
		gap: var(--gutter);
		margin-bottom: 10px;
	}
	ul {
		margin: 0;
		padding-left: 18px;
		font-size: var(--text-sm);
	}
	.small {
		font-size: var(--text-xs);
	}
	.toggle {
		display: flex;
		align-items: center;
		gap: 12px;
		margin: 12px 0 8px;
	}
	.state[data-state='on'] {
		color: var(--accent);
	}
	.demo {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
	}
	.err {
		color: var(--block);
	}
</style>
