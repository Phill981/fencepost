<script lang="ts">
	/**
	 * Portfolio header action: pick sites + period, open the branded,
	 * printable client report in a new tab. All sites are selected by default.
	 * Without a control plane there is no report (never invented numbers), so
	 * the button is disabled with an explanation.
	 */
	import { clientReportUrl, hasControlPlane, type ReportRange } from '$lib/api/whitelabel';
	import { t } from '$lib/i18n';

	interface SiteLike {
		id: string;
		name: string;
		domains: string[];
	}

	let { sites, range = '7d' }: { sites: SiteLike[]; range?: ReportRange } = $props();

	let open = $state(false);
	let excluded: string[] = $state([]);
	let chosenRange: ReportRange | null = $state(null);
	const period = $derived(chosenRange ?? range);
	const selected = $derived(sites.filter((s) => !excluded.includes(s.id)).map((s) => s.id));
	const url = $derived(clientReportUrl(selected, period));
	const available = hasControlPlane();

	function toggle(id: string, on: boolean) {
		excluded = on ? excluded.filter((x) => x !== id) : [...excluded, id];
	}

	let trigger: HTMLButtonElement | undefined = $state();

	function onkeydown(e: KeyboardEvent) {
		if (open && e.key === 'Escape') {
			e.stopPropagation();
			open = false;
			trigger?.focus();
		}
	}

	function launch() {
		if (!url) return;
		window.open(url, '_blank', 'noopener');
		open = false;
	}
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="wrap" {onkeydown}>
	<button
		type="button"
		class="btn"
		aria-expanded={open}
		aria-controls="client-report-menu"
		disabled={!available || sites.length === 0}
		bind:this={trigger}
		title={available ? t('cr.title') : t('cr.needsControl')}
		onclick={() => (open = !open)}>{t('cr.button')}</button
	>
	{#if open}
		<div class="menu panel" id="client-report-menu" role="dialog" aria-label={t('cr.button')}>
			<fieldset>
				<legend>{t('cr.sites')}</legend>
				{#each sites as s (s.id)}
					<label class="opt">
						<input
							type="checkbox"
							checked={!excluded.includes(s.id)}
							onchange={(e) => toggle(s.id, e.currentTarget.checked)}
						/>
						<span class="mono">{s.domains[0] || s.name}</span>
					</label>
				{/each}
			</fieldset>
			<fieldset class="range">
				<legend>{t('cr.period')}</legend>
				{#each ['7d', '30d'] as const as r (r)}
					<label class="opt">
						<input
							type="radio"
							name="client-report-range"
							checked={period === r}
							onchange={() => (chosenRange = r)}
						/>
						{r === '7d' ? t('cr.last7') : t('cr.last30')}
					</label>
				{/each}
			</fieldset>
			<p class="note">
				{t('cr.note1')} <a href="/settings#white-label">{t('cr.settings')}</a>.
			</p>
			<button type="button" class="btn btn-primary" disabled={!url} onclick={launch}>
				{t('cr.open', { n: selected.length })}
			</button>
		</div>
	{/if}
</div>

<style>
	.wrap {
		position: relative;
	}
	.menu {
		position: absolute;
		right: 0;
		top: calc(100% + 6px);
		z-index: 20;
		width: min(300px, calc(100vw - 32px));
		padding: 12px;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	fieldset {
		border: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 4px;
		max-height: 220px;
		overflow-y: auto;
	}
	fieldset.range {
		flex-direction: row;
		flex-wrap: wrap;
		gap: 12px;
	}
	legend {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin-bottom: 4px;
	}
	.opt {
		display: flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-sm);
		min-width: 0;
		overflow-wrap: anywhere;
	}
	.note {
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
</style>
