<script lang="ts">
	import { api } from '$lib/api';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import PublicReportPanel from '$lib/components/report/PublicReportPanel.svelte';
	import BenchmarkConsentPanel from '$lib/components/benchmarks/BenchmarkConsentPanel.svelte';
	import WhiteLabelPanel from '$lib/components/whitelabel/WhiteLabelPanel.svelte';
	import type { ApiToken, Member, OrgSettings, Site } from '$lib/types';
	import {
		UNAVAILABLE as REGION_UNAVAILABLE,
		changeSummary,
		explanation,
		fetchSiteRegion,
		regionName,
		saveSiteRegion,
		type SiteRegion
	} from '$lib/api/region';

	let members: Member[] = $state([]);
	let sites: Site[] = $state([]);
	let tokens: ApiToken[] = $state([]);
	let org: OrgSettings | null = $state(null);

	$effect(() => {
		api.members().then((m) => (members = m));
		api.sites().then((s) => (sites = s));
		api.apiTokens().then((t) => (tokens = t));
		api.orgSettings().then((o) => (org = o));
		fetchSiteRegion().then((r) => {
			region = r;
			regionChoice = r?.region ?? '';
			regionLoaded = true;
		});
	});

	// Data region of the selected site: editable only while the control plane
	// says nothing has been stored under it yet (it explains why otherwise).
	let region: SiteRegion | null = $state(null);
	let regionLoaded = $state(false);
	let regionChoice = $state('');
	let regionConfirming = $state(false);
	let regionBusy = $state(false);
	let regionError = $state('');

	async function saveRegion() {
		regionBusy = true;
		regionError = '';
		regionConfirming = false;
		try {
			region = await saveSiteRegion(regionChoice);
			regionChoice = region.region;
		} catch (e) {
			regionError = e instanceof Error ? e.message : 'Could not change the data region.';
			regionChoice = region?.region ?? regionChoice;
		} finally {
			regionBusy = false;
		}
	}

	let revoking: ApiToken | null = $state(null);
	let newTokenLabel = $state('');
	let mintedToken = $state('');

	function createToken() {
		if (!newTokenLabel.trim()) return;
		mintedToken = `fp_mgmt_${Math.random().toString(36).slice(2, 10)}${Math.random().toString(36).slice(2, 10)}`;
		tokens = [
			...tokens,
			{
				id: `tok_${tokens.length + 1}`,
				label: newTokenLabel.trim(),
				prefix: mintedToken.slice(0, 12) + '…',
				createdAt: new Date().toISOString().slice(0, 10),
				lastUsed: null
			}
		];
		newTokenLabel = '';
	}

	let deleteText = $state('');
	let confirmingDelete = $state(false);
	let deleted = $state(false);
</script>

<PageHeader title="Settings" showRange={false} />

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	<section class="col-span-7 panel section">
		<h2>Members</h2>
		<div class="panel-inset">
			<table class="data">
				<thead><tr><th>Name</th><th>Email</th><th>Role</th></tr></thead>
				<tbody>
					{#each members as m (m.id)}
						<tr>
							<td>{m.name}</td>
							<td class="mono">{m.email}</td>
							<td class="mono">{m.role}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>

	<section class="col-span-5 panel section">
		<h2>Sites</h2>
		<div class="panel-inset">
			<table class="data">
				<thead><tr><th>Site</th><th>Domain</th><th>Key</th></tr></thead>
				<tbody>
					{#each sites as s (s.id)}
						<tr>
							<td class="mono">{s.name}</td>
							<td class="mono">{s.domain}</td>
							<td class="mono">{s.id}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</section>

	{#if org}
		<section class="col-span-5 panel section">
			<h2>Data</h2>
			<div class="field region" id="data-region">
				<small>
					Data region{#if region?.demo}<span class="demo mono">demo</span>{/if}
				</small>
				{#if !regionLoaded}
					<p class="muted">Loading…</p>
				{:else if region === null}
					<p class="muted">{REGION_UNAVAILABLE}</p>
				{:else}
					<select
						class="input"
						aria-label="Data region"
						bind:value={regionChoice}
						disabled={!region.editable || regionBusy}
					>
						{#each region.regions as r (r.id)}
							<option value={r.id} disabled={!r.available && r.id !== region.region}>
								{r.label} ({r.location}){r.available ? '' : ' — not available here'}
							</option>
						{/each}
					</select>
					<p class="muted small">{explanation(region)}</p>
					{#if !region.editable && region.lockedReason}
						<p class="muted small">{region.lockedReason}</p>
					{/if}
					{#if region.editable && regionChoice !== region.region}
						{#if regionConfirming}
							<ConfirmLine
								summary={changeSummary(region, regionChoice)}
								confirmLabel="Change region"
								onconfirm={saveRegion}
								oncancel={() => {
									regionConfirming = false;
									regionChoice = region?.region ?? regionChoice;
								}}
							/>
						{:else}
							<button class="btn" disabled={regionBusy} onclick={() => (regionConfirming = true)}
								>Use {regionName(region, regionChoice)}…</button
							>
						{/if}
					{/if}
					{#if regionError}<p class="error small">{regionError}</p>{/if}
					<p class="muted small">
						New sites in this organization start in {regionName(region, region.orgDefault)}.
					</p>
				{/if}
			</div>
			<label class="field">
				<small>Traffic sample retention</small>
				<select class="input" bind:value={org.retentionDays}>
					<option value={30}>30 days</option>
					<option value={90}>90 days</option>
					<option value={365}>365 days</option>
				</select>
			</label>
			<p class="muted">Aggregated counts are kept for 2 years regardless of sample retention.</p>
		</section>
	{/if}

	<section class="col-span-7 panel section">
		<h2>Management API tokens</h2>
		<div class="panel-inset" style="margin-bottom: 12px;">
			<table class="data">
				<thead
					><tr><th>Label</th><th>Token</th><th>Created</th><th>Last used</th><th></th></tr></thead
				>
				<tbody>
					{#each tokens as t (t.id)}
						<tr>
							<td>{t.label}</td>
							<td class="mono">{t.prefix}</td>
							<td class="mono">{t.createdAt}</td>
							<td class="mono">{t.lastUsed ?? 'never'}</td>
							<td style="text-align: right;">
								<button class="btn btn-danger" onclick={() => (revoking = t)}>Revoke</button>
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if revoking}
			<ConfirmLine
				summary={`Revoke the "${revoking.label}" token — anything still using it loses management-API access immediately.`}
				confirmLabel="Revoke"
				danger
				onconfirm={() => {
					tokens = tokens.filter((t) => t.id !== revoking?.id);
					revoking = null;
				}}
				oncancel={() => (revoking = null)}
			/>
		{/if}
		<div style="display: flex; gap: 8px; margin-top: 8px;">
			<input class="input" placeholder="token label (e.g. terraform)" bind:value={newTokenLabel} />
			<button class="btn" onclick={createToken}>Create token</button>
		</div>
		{#if mintedToken}
			<p class="panel mono" style="margin-top: 8px; padding: 8px 12px;">
				{mintedToken} — copy it now; it is shown once.
			</p>
		{/if}
	</section>

	<div class="col-span-12"><PublicReportPanel {sites} /></div>

	<div class="col-span-12"><BenchmarkConsentPanel /></div>

	<div class="col-span-12"><WhiteLabelPanel /></div>

	<section class="col-span-12 panel section danger-zone">
		<h2>Delete organization</h2>
		{#if deleted}
			<p class="muted">Organization deletion scheduled. (Demo: nothing actually happened.)</p>
		{:else}
			<p class="muted" style="margin-bottom: 8px;">
				Removes all sites, policies, tokens and traffic data after a 7-day grace period. Type the
				org name <span class="mono">{org?.orgName}</span> to arm the button.
			</p>
			<div style="display: flex; gap: 8px; align-items: center;">
				<input
					class="input mono"
					placeholder={org?.orgName}
					bind:value={deleteText}
					aria-label="Type org name to confirm"
				/>
				<button
					class="btn btn-danger"
					disabled={deleteText !== org?.orgName}
					onclick={() => (confirmingDelete = true)}>Delete org…</button
				>
			</div>
			{#if confirmingDelete}
				<div style="margin-top: 8px;">
					<ConfirmLine
						summary={`Delete ${org?.orgName} and all its data after a 7-day grace period — members are notified by email.`}
						confirmLabel="Delete organization"
						danger
						onconfirm={() => {
							deleted = true;
							confirmingDelete = false;
						}}
						oncancel={() => (confirmingDelete = false)}
					/>
				</div>
			{/if}
		{/if}
	</section>
</div>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 12px;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 2px;
		margin-bottom: 12px;
		max-width: 280px;
	}
	.field.region {
		max-width: none;
		gap: 6px;
	}
	.field.region select {
		max-width: 280px;
	}
	.small {
		font-size: var(--text-xs);
	}
	.error {
		color: var(--block);
	}
	.demo {
		margin-left: 6px;
		font-size: var(--text-xs);
		padding: 1px 6px;
		border: 1px dashed var(--rule);
		border-radius: var(--radius);
		color: var(--ink-2);
	}
	.danger-zone {
		border-color: var(--block);
	}
	.danger-zone h2 {
		color: var(--block);
	}
</style>
