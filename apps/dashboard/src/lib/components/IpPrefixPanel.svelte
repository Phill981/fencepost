<script lang="ts">
	import { downloadJson } from '$lib/api/account';
	import {
		confirmMatches,
		looksLikeIp,
		receiptFilename,
		rowsFound,
		type DsrApi,
		type DsrReceipt,
		type DsrSearch,
		type TableCount
	} from '$lib/api/dsr';
	import { t } from '$lib/i18n';
	import { fmtDateTime, fmtInt } from '$lib/utils/format';

	/* A data-subject request by IP prefix: search (dry run, counts per site in
	   its own region) → type the network → delete → download the confirmation.
	   Used by Settings (owners) and the admin panel's org page. */
	let {
		api,
		sites,
		idPrefix = 'dsr'
	}: {
		api: DsrApi;
		sites: { id: string; name: string }[];
		idPrefix?: string;
	} = $props();

	let prefix = $state('');
	let siteId = $state('');
	let found = $state<DsrSearch | null>(null);
	let receipt = $state<DsrReceipt | null>(null);
	let typed = $state('');
	let busy = $state(false);
	let error = $state('');

	const searchable = $derived(looksLikeIp(prefix));
	const total = $derived(found ? rowsFound(found.totals) : 0);
	const canDelete = $derived(
		found !== null &&
			total > 0 &&
			found.sites.some((s) => s.store === 'configured') &&
			confirmMatches(typed, found.confirm_text)
	);

	const count = (v: TableCount | undefined) => (v === 'absent' ? t('dsr.absent') : fmtInt(v ?? 0));
	const when = (v: string | null | undefined) => (v ? fmtDateTime(v.replace(' ', 'T') + 'Z') : '—');

	async function search(e: SubmitEvent) {
		e.preventDefault();
		busy = true;
		error = '';
		receipt = null;
		typed = '';
		try {
			found = await api.search({ prefix, site_id: siteId || null });
		} catch (err) {
			found = null;
			error = err instanceof Error ? err.message : t('dsr.failed');
		} finally {
			busy = false;
		}
	}

	async function remove() {
		if (!found) return;
		busy = true;
		error = '';
		try {
			receipt = await api.remove({
				prefix: found.prefix,
				site_id: siteId || null,
				confirm: found.confirm_token,
				confirm_text: typed
			});
			found = null;
			typed = '';
		} catch (err) {
			error = err instanceof Error ? err.message : t('dsr.failed');
		} finally {
			busy = false;
		}
	}
</script>

<div class="dsr" data-testid="dsr-panel">
	<p class="muted small">{t('dsr.intro')}</p>
	<form class="row" onsubmit={search}>
		<label class="field grow">
			<small>{t('dsr.prefixLabel')}</small>
			<input
				class="input mono"
				id="{idPrefix}-prefix"
				bind:value={prefix}
				placeholder="203.0.113.7 · 2001:db8:1::/48"
				maxlength="100"
				autocomplete="off"
				spellcheck="false"
			/>
		</label>
		<label class="field">
			<small>{t('dsr.scope')}</small>
			<select class="input" bind:value={siteId}>
				<option value="">{t('dsr.allSites')}</option>
				{#each sites as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
			</select>
		</label>
		<button class="btn" disabled={busy || !searchable}>{t('dsr.search')}</button>
	</form>

	{#if found}
		<div class="result" role="status">
			<p>
				{t('dsr.network')} <span class="mono">{found.prefix}</span>
			</p>
			{#if !found.stores_configured}
				<p class="warn small" role="alert">
					{found.sites.every((s) => s.store !== 'configured')
						? t('dsr.noStore')
						: t('dsr.someUnsearched', { count: found.unsearched_sites.length })}
				</p>
			{/if}
			<div class="panel-inset">
				<table class="data">
					<thead>
						<tr>
							<th>{t('dsr.site')}</th>
							<th>{t('dsr.region')}</th>
							<th>{t('dsr.events')}</th>
							<th>{t('dsr.ledger')}</th>
							<th>{t('dsr.features')}</th>
							<th>{t('dsr.firstSeen')}</th>
							<th>{t('dsr.lastSeen')}</th>
						</tr>
					</thead>
					<tbody>
						{#each found.sites as s (s.site_id)}
							<tr>
								<td>{s.name}</td>
								<td class="mono">{s.region}</td>
								{#if s.store === 'configured'}
									<td class="mono">{count(s.events)}</td>
									<td class="mono">{count(s.crawl_ledger)}</td>
									<td class="mono">{count(s.features)}</td>
									<td class="mono">{when(s.first_seen)}</td>
									<td class="mono">{when(s.last_seen)}</td>
								{:else}
									<td colspan="5" class="muted">{t('dsr.notConfigured')}</td>
								{/if}
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if total === 0}
				<p class="muted small">{t('dsr.nothing')}</p>
			{:else}
				<p class="small">{t('dsr.willDelete', { count: total })}</p>
				<div class="row">
					<label class="field grow">
						<small>{t('dsr.typeToConfirm', { prefix: found.confirm_text })}</small>
						<input
							class="input mono"
							id="{idPrefix}-confirm"
							bind:value={typed}
							autocomplete="off"
							spellcheck="false"
						/>
					</label>
					<button class="btn btn-danger" disabled={busy || !canDelete} onclick={remove}
						>{t('dsr.delete')}</button
					>
				</div>
				<p class="muted small">{t('dsr.notCovered')}</p>
			{/if}
		</div>
	{/if}

	{#if receipt}
		<div class="result" role="status" data-testid="dsr-receipt">
			<p>
				{t('dsr.deleted', { count: rowsFound(receipt.totals), prefix: receipt.prefix })}
			</p>
			<p class="muted small">
				{t('dsr.receiptId')} <span class="mono">{receipt.receipt_id}</span> · {fmtDateTime(
					receipt.deleted_at
				)}
			</p>
			<button
				class="btn"
				type="button"
				onclick={() => receipt && downloadJson(receipt, receiptFilename(receipt))}
				>{t('dsr.download')}</button
			>
		</div>
	{/if}
	{#if error}<p class="error small" role="alert">{error}</p>{/if}
</div>

<style>
	.dsr {
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.row {
		display: flex;
		align-items: flex-end;
		gap: 8px;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.grow {
		flex: 1;
	}
	.result {
		display: flex;
		flex-direction: column;
		gap: 8px;
		margin-top: 8px;
	}
	.warn {
		color: var(--warn-text);
	}
</style>
