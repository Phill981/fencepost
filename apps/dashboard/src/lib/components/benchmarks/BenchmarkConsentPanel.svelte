<script lang="ts">
	/**
	 * Org-level opt-in to benchmarks + recommendations (give-to-get: only orgs
	 * that share can see). Spells out exactly what is and is never shared —
	 * the lists come from the control plane so copy and behaviour agree.
	 */
	import { consentApi, type Consent } from '$lib/api/benchmarks';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';

	let consent: Consent | null = $state(null);
	let busy = $state(false);
	let error = $state('');
	let confirming = $state(false);

	$effect(() => {
		consentApi
			.get()
			.then((c) => (consent = c))
			.catch(() => (error = 'Could not load the benchmark setting.'));
	});

	async function set(value: boolean) {
		busy = true;
		error = '';
		confirming = false;
		try {
			consent = await consentApi.set(value);
		} catch {
			error = 'Could not change the setting. Owner or admin role required.';
		} finally {
			busy = false;
		}
	}
</script>

<section class="panel section" id="benchmarks">
	<h2>
		Benchmarks &amp; recommendations
		{#if consent?.demo}<span class="demo mono">demo</span>{/if}
	</h2>
	{#if consent === null}
		<p class="muted">{error || 'Loading…'}</p>
	{:else}
		<p class="lead">
			Compare your bot traffic with similar sites and get policy suggestions such as "88% of similar
			sites block Bytespider". It is give-to-get: only organizations that share can see benchmarks.
			Off by default.
		</p>
		<div class="cols">
			<div>
				<h3>What is shared, as anonymized aggregates</h3>
				<ul>
					{#each consent.shared as item (item)}<li>{item}</li>{/each}
				</ul>
			</div>
			<div>
				<h3>Never shared</h3>
				<ul>
					{#each consent.neverShared as item (item)}<li>{item}</li>{/each}
				</ul>
			</div>
		</div>
		<p class="muted small">
			No number is ever shown from fewer than {consent.minSites} sites across {consent.minOrgs}
			organizations, and your own organization's sites are never part of the cohort you see.
		</p>
		<div class="toggle">
			<span class="mono state" data-state={consent.shareBenchmarks ? 'on' : 'off'}>
				{consent.shareBenchmarks ? 'Sharing: on' : 'Sharing: off'}
			</span>
			{#if consent.shareBenchmarks}
				<button class="btn" disabled={busy} onclick={() => (confirming = true)}
					>Stop sharing…</button
				>
			{:else}
				<button class="btn btn-primary" disabled={busy} onclick={() => set(true)}
					>Share and see benchmarks</button
				>
			{/if}
		</div>
		{#if confirming}
			<ConfirmLine
				summary="Stop sharing — your sites leave every cohort at once, and Benchmarks and Recommendations turn off for your org."
				confirmLabel="Stop sharing"
				danger
				onconfirm={() => set(false)}
				oncancel={() => (confirming = false)}
			/>
		{/if}
		{#if error}<p class="err small" role="alert">{error}</p>{/if}
	{/if}
</section>

<style>
	.section {
		padding: var(--gutter);
	}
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
		font-size: var(--text-xs);
		font-weight: 400;
		padding: 1px 6px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
	.err {
		color: var(--block);
	}
</style>
