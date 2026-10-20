<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import AuditTable from '$lib/admin/AuditTable.svelte';
	import DeleteFlow from '$lib/admin/DeleteFlow.svelte';
	import IpPrefixPanel from '$lib/components/IpPrefixPanel.svelte';
	import { AdminError, admin, adminDsrApi } from '$lib/admin/api';
	import { eur } from '$lib/admin/format';
	import { load, reload } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtDate, fmtDateTime } from '$lib/utils/format';

	const PLANS = ['free', 'starter', 'growth', 'agency'];
	const id = page.params.id ?? '';
	const data = load(admin.org(id));

	let note = $state('');
	let plan = $state('');
	let days = $state(7);
	let busy = $state(false);
	let message = $state('');
	let error = $state('');

	async function act(action: string, body: unknown = {}) {
		busy = true;
		error = '';
		message = '';
		try {
			await load(admin.orgAction(id, action, body));
			message = t('admin.done');
			setTimeout(reload, 600);
		} catch (e) {
			error = e instanceof AdminError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>{t('admin.navOrgs')} — {t('admin.title')}</title></svelte:head>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then o}
	<div class="head-row">
		<div>
			<p class="note-line"><a href="/admin/orgs">{t('admin.navOrgs')}</a></p>
			<h1 class="page-title">{o.name}</h1>
		</div>
		<div class="actions">
			{#if o.suspended}<span class="badge badge-block">{t('admin.suspended')}</span>{/if}
			{#if o.test_mode}<span class="badge badge-warn">{t('admin.testMode')}</span>{/if}
		</div>
	</div>

	<div class="grid-2">
		<section class="panel section">
			<h2>{t('admin.planAndBilling')}</h2>
			<dl class="kv">
				<dt>{t('admin.plan')}</dt>
				<dd>
					{o.plan}{#if o.plan_override_at}
						<span class="badge badge-ink"
							>{t('admin.overrideSince', { at: fmtDate(o.plan_override_at) })}</span
						>{/if}
				</dd>
				<dt>{t('admin.subscription')}</dt>
				<dd>
					{o.subscription_status ?? '—'}{#if o.cancel_at_period_end}
						· {t('admin.cancelsAt', {
							at: o.current_period_end ? fmtDate(o.current_period_end) : '—'
						})}{/if}
				</dd>
				<dt>{t('admin.trialEnds')}</dt>
				<dd>{o.trial_ends_at ? fmtDateTime(o.trial_ends_at) : '—'}</dd>
				<dt>{t('admin.graceUntil')}</dt>
				<dd>{o.grace_until ? fmtDateTime(o.grace_until) : '—'}</dd>
				<dt>{t('admin.stripeCustomer')}</dt>
				<dd class="mono">{o.stripe_customer_id ?? '—'}</dd>
				<dt>{t('admin.region')}</dt>
				<dd>{o.region}</dd>
				<dt>{t('admin.country')}</dt>
				<dd>{o.country ?? '—'}</dd>
				<dt>{t('admin.companySize')}</dt>
				<dd>{o.company_size ?? '—'}</dd>
				<dt>{t('admin.created')}</dt>
				<dd>{fmtDateTime(o.created_at)}</dd>
			</dl>
		</section>
		<section class="panel section">
			<h2>{t('admin.actions')}</h2>
			<label class="field">
				<span>{t('admin.noteOptional')}</span>
				<input class="input" bind:value={note} maxlength="1000" />
			</label>
			<div class="btn-row">
				{#if o.suspended}
					<button class="btn" disabled={busy} onclick={() => act('unsuspend', { note })}
						>{t('admin.unsuspend')}</button
					>
				{:else}
					<button class="btn btn-danger" disabled={busy} onclick={() => act('suspend', { note })}
						>{t('admin.suspend')}</button
					>
				{/if}
			</div>
			<div class="inline">
				<label class="field">
					<span>{t('admin.changePlan')}</span>
					<select class="input" bind:value={plan}>
						<option value="">—</option>
						{#each PLANS as p (p)}<option value={p}>{p}</option>{/each}
					</select>
				</label>
				<button class="btn" disabled={busy || !plan} onclick={() => act('plan', { plan, note })}
					>{t('admin.applyPlan')}</button
				>
			</div>
			<p class="note-line">{t('admin.planOverrideNote')}</p>
			<div class="inline">
				<label class="field">
					<span>{t('admin.extendTrialDays')}</span>
					<input class="input" type="number" min="1" max="90" bind:value={days} />
				</label>
				<button
					class="btn"
					disabled={busy || !!o.stripe_subscription_id}
					onclick={() => act('trial', { days, note })}>{t('admin.extendTrial')}</button
				>
			</div>
			{#if message}<p class="note-line" role="status">{message}</p>{/if}
			{#if error}<p role="alert">{error}</p>{/if}
			<DeleteFlow
				label={t('admin.deleteOrg')}
				preview={() => admin.orgAction(id, 'delete', {})}
				confirm={(token) => admin.orgAction(id, 'delete', { confirm: token })}
				ondone={() => goto('/admin/orgs')}
			/>
		</section>
	</div>

	<div class="grid-2">
		<section class="panel section">
			<h2>{t('admin.members')}</h2>
			<table class="data">
				<thead><tr><th>{t('admin.email')}</th><th>{t('admin.role')}</th></tr></thead>
				<tbody>
					{#each o.members as m (m.id)}
						<tr>
							<td><a href={`/admin/users/${m.id}`}>{m.email}</a></td>
							<td>{m.role}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</section>
		<section class="panel section">
			<h2>{t('admin.sites')}</h2>
			<table class="data">
				<thead
					><tr
						><th>{t('admin.site')}</th><th>{t('admin.status')}</th><th class="num"
							>{t('admin.keys')}</th
						><th>{t('admin.lastSeen')}</th></tr
					></thead
				>
				<tbody>
					{#each o.sites as s (s.id)}
						<tr>
							<td>{s.name} <span class="muted mono">{s.domains.join(', ')}</span></td>
							<td>{s.status}</td>
							<td class="num mono">{s.keys}</td>
							<td>{s.last_seen_at ? fmtDateTime(s.last_seen_at) : '—'}</td>
						</tr>
					{:else}
						<tr><td colspan="4" class="muted">{t('admin.noRows')}</td></tr>
					{/each}
				</tbody>
			</table>
		</section>
	</div>

	<section class="panel section" data-testid="admin-dsr">
		<h2>{t('dsr.title')}</h2>
		<IpPrefixPanel
			api={adminDsrApi(id)}
			sites={o.sites.map((s) => ({ id: s.id, name: s.name }))}
			idPrefix="admin-dsr"
		/>
	</section>

	<section class="panel section">
		<h2>{t('admin.invoices')}</h2>
		{#if o.invoices === null}
			<p class="note-line">{t('admin.noInvoices')}</p>
		{:else}
			<table class="data">
				<thead
					><tr
						><th>{t('admin.number')}</th><th>{t('admin.status')}</th><th class="num"
							>{t('admin.amountEur')}</th
						><th>{t('admin.when')}</th></tr
					></thead
				>
				<tbody>
					{#each o.invoices as inv (inv.id)}
						<tr>
							<td class="mono">{inv.number}</td>
							<td>{inv.status}</td>
							<td class="num mono">{eur(inv.total_cents)}</td>
							<td>{inv.created ? fmtDate(inv.created) : '—'}</td>
						</tr>
					{:else}
						<tr><td colspan="4" class="muted">{t('admin.noRows')}</td></tr>
					{/each}
				</tbody>
			</table>
		{/if}
	</section>

	<section class="panel section">
		<h2>{t('admin.adminTrail')}</h2>
		<AuditTable rows={o.audit} name={`audit-${o.id}`} />
	</section>
	<section class="panel section">
		<h2>{t('admin.orgActivity')}</h2>
		<table class="data">
			<thead
				><tr><th>{t('admin.when')}</th><th>{t('admin.actor')}</th><th>{t('admin.action')}</th></tr
				></thead
			>
			<tbody>
				{#each o.activity as a, i (i)}
					<tr>
						<td>{fmtDateTime(a.at)}</td>
						<td>{a.actor}</td>
						<td class="mono">{a.action}</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}

<style>
	.btn-row {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin: 12px 0;
	}
	.inline {
		display: flex;
		align-items: flex-end;
		gap: 8px;
		margin-top: 10px;
	}
</style>
