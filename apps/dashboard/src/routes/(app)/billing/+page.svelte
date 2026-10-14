<script lang="ts">
	import { api } from '$lib/api';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import PageHeader from '$lib/components/PageHeader.svelte';
	import type { BillingInfo } from '$lib/types';
	import { fmtNum, fmtUsd } from '$lib/utils/format';

	let billing: BillingInfo | null = $state(null);
	let capInput = $state(0);
	let confirmingCap = $state(false);

	$effect(() => {
		api.billing().then((b) => {
			billing = b;
			capInput = b.spendCapUsd;
		});
	});

	const usagePct = $derived.by(() =>
		billing ? Math.min(100, Math.round((billing.usedRequests / billing.includedRequests) * 100)) : 0
	);
</script>

<PageHeader title="Billing" showRange={false}>
	{#snippet action()}
		{#if billing}
			<a href={billing.portalUrl} class="btn" style="text-decoration: none;">Stripe portal</a>
		{/if}
	{/snippet}
</PageHeader>

<div class="content p-6 grid grid-cols-12 gap-4" style="align-content: start;">
	{#if billing}
		<section class="col-span-4 panel section">
			<h2>Plan</h2>
			<p class="plan mono">{billing.plan}</p>
			<p class="muted">
				{fmtUsd(billing.pricePerMonthUsd)}/month · {fmtNum(billing.includedRequests)} requests included
			</p>
			{#if billing.trialDaysLeft > 0}
				<p class="trial panel-inset mono">Trial: {billing.trialDaysLeft} days left</p>
			{/if}
		</section>

		<section class="col-span-8 panel section">
			<h2>Usage this month</h2>
			<p class="mono" style="margin-bottom: 8px;">
				{fmtNum(billing.usedRequests)} / {fmtNum(billing.includedRequests)} requests ({usagePct}%)
			</p>
			<svg
				viewBox="0 0 100 2"
				preserveAspectRatio="none"
				style="width: 100%; height: 12px; display: block;"
				role="img"
				aria-label="usage meter {usagePct}%"
			>
				<rect x="0" y="0" width="100" height="2" fill="var(--rule)" />
				<rect
					x="0"
					y="0"
					width={usagePct}
					height="2"
					fill={usagePct > 90 ? 'var(--warn)' : 'var(--accent)'}
				/>
			</svg>

			<h2 style="margin-top: 24px;">Spend cap</h2>
			<div style="display: flex; gap: 8px; align-items: center;">
				<input
					class="input mono"
					type="number"
					min="0"
					step="10"
					bind:value={capInput}
					style="width: 120px;"
					aria-label="Spend cap in USD"
				/>
				<span class="muted"
					>USD / month — traffic over the cap is classified but not billed; policies keep running.</span
				>
				{#if capInput !== billing.spendCapUsd && !confirmingCap}
					<button class="btn btn-primary" onclick={() => (confirmingCap = true)}>Update cap</button>
				{/if}
			</div>
			{#if confirmingCap}
				<div style="margin-top: 8px;">
					<ConfirmLine
						summary={`Set the monthly spend cap to ${fmtUsd(capInput)} (was ${fmtUsd(billing.spendCapUsd)}).`}
						onconfirm={() => {
							if (billing) billing.spendCapUsd = capInput;
							confirmingCap = false;
						}}
						oncancel={() => {
							capInput = billing?.spendCapUsd ?? 0;
							confirmingCap = false;
						}}
					/>
				</div>
			{/if}
		</section>

		<section class="col-span-12 panel section">
			<h2>Invoices</h2>
			<div class="panel-inset">
				<table class="data">
					<thead
						><tr><th>Invoice</th><th>Date</th><th class="num">Amount</th><th>Status</th></tr></thead
					>
					<tbody>
						{#each billing.invoices as inv (inv.id)}
							<tr>
								<td class="mono">{inv.id}</td>
								<td class="mono">{inv.date}</td>
								<td class="num">{fmtUsd(inv.amountUsd)}</td>
								<td>
									<span class="badge {inv.status === 'paid' ? 'badge-allow' : 'badge-warn'}"
										>{inv.status}</span
									>
								</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			<p class="muted" style="margin-top: 8px;">
				Download PDFs and manage payment methods in the <a href={billing.portalUrl}>Stripe portal</a
				>.
			</p>
		</section>
	{:else}
		<p class="muted col-span-12">Loading…</p>
	{/if}
</div>

<style>
	.section {
		padding: var(--gutter);
	}
	.section h2 {
		margin-bottom: 8px;
	}
	.plan {
		font-size: var(--text-xl);
	}
	.trial {
		margin-top: 12px;
		padding: 6px 10px;
		display: inline-block;
		font-size: var(--text-xs);
		color: var(--warn);
		border-color: var(--warn);
	}
</style>
