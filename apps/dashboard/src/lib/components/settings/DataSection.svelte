<script lang="ts">
	import { goto } from '$app/navigation';
	import { ApiError } from '$lib/api/auth';
	import { setCsrfToken } from '$lib/api/csrf';
	import {
		accountApi,
		downloadJson,
		type DeletionPlan,
		type OrgMember,
		type PlanOrg
	} from '$lib/api/account';
	import { session } from '$lib/auth/session.svelte';
	import { deletionState } from '$lib/account/deletion';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { toast } from '$lib/toast.svelte';
	import { t } from '$lib/i18n';

	/* Settings → Your data: the account export (JSON) and "Delete my
	   account". Deleting is refused while the user is the last owner of an
	   org other people belong to (ownership can move right here); orgs only
	   the user belongs to go with the account after an explicit tick; the
	   address is typed to confirm, plus a 2FA code when that is on. */
	const me = $derived(session.me);

	let exporting = $state(false);
	let error = $state('');

	async function exportData() {
		exporting = true;
		error = '';
		try {
			const data = await accountApi.exportData();
			const stamp = String(data.exported_at ?? new Date().toISOString()).slice(0, 10);
			downloadJson(data, `fencepost-account-${stamp}.json`);
			toast(t('acct.data.exported'));
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('acct.data.exportFailed');
		} finally {
			exporting = false;
		}
	}

	let open = $state(false);
	let plan: DeletionPlan | null = $state(null);
	let members: Record<string, OrgMember[]> = $state({});
	let heir: Record<string, string> = $state({});
	let ack = $state(false);
	let typed = $state('');
	let code = $state('');
	let busy = $state(false);

	const status = $derived(
		deletionState(plan, { typed, email: me?.email ?? '', ackOrgs: ack, code })
	);

	async function loadPlan() {
		plan = await accountApi.deletionPlan();
		const lists = await Promise.all(
			plan.blocking.map(async (o) => [o.id, await accountApi.members(o.id)] as const)
		);
		members = Object.fromEntries(
			lists.map(([id, list]) => [id, list.filter((m) => m.user_id !== me?.id)])
		);
	}

	async function start() {
		open = true;
		error = '';
		try {
			await loadPlan();
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('acct.delete.failed');
		}
	}

	async function transfer(org: PlanOrg) {
		const userId = heir[org.id];
		if (!userId) return;
		busy = true;
		error = '';
		try {
			const out = await accountApi.makeOwner(org.id, userId);
			toast(t('acct.delete.ownerMade', { email: out.email, org: org.name }));
			await loadPlan();
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	async function remove() {
		if (status !== 'ready' || !plan || !me) return;
		busy = true;
		error = '';
		const withOrgs = plan.deleted_with_account.length > 0;
		try {
			const preview = await accountApi.deleteAccount({ delete_owned_orgs: withOrgs });
			if (!('confirm_token' in preview)) throw new Error(t('acct.delete.failed'));
			await accountApi.deleteAccount({
				delete_owned_orgs: withOrgs,
				confirm: preview.confirm_token,
				confirm_email: typed.trim(),
				...(plan.mfa_required ? { code: code.replace(/\s/g, '') } : {})
			});
			setCsrfToken(null);
			session.me = null;
			session.mode = null;
			await goto('/login?deleted=1', { replaceState: true });
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('acct.delete.failed');
			busy = false;
		}
	}

	const orgLine = (o: PlanOrg) =>
		`${o.name} · ${t('acct.delete.members', { count: o.members })} · ${t('acct.delete.sites', { count: o.sites })}`;
</script>

{#if me}
	<section class="col-span-12 panel section acct" id="your-data" aria-labelledby="settings-data">
		<header class="acct-head">
			<div class="grow">
				<h2 id="settings-data">{t('acct.data.title')}</h2>
				<p class="muted lede">{t('acct.data.lede')}</p>
			</div>
		</header>

		<div class="row">
			<button type="button" class="btn" disabled={exporting} onclick={exportData}
				>{exporting ? t('common.loading') : t('acct.data.export')}</button
			>
			<p class="note">{t('acct.data.exportHint')}</p>
		</div>

		<div class="danger panel-inset" aria-labelledby="settings-delete" role="group">
			<h3 id="settings-delete">{t('acct.delete.title')}</h3>
			<p class="note">{t('acct.delete.lede')}</p>

			{#if !open}
				<button type="button" class="btn btn-danger" onclick={start}
					>{t('acct.delete.start')}</button
				>
			{:else if !plan}
				<p class="muted" role="status">{t('common.loading')}</p>
			{:else}
				{#if plan.blocking.length > 0}
					<p class="warn-line" role="alert">{t('acct.delete.blocked')}</p>
					<ul class="orgs">
						{#each plan.blocking as o (o.id)}
							<li>
								<span class="org">{orgLine(o)}</span>
								<span class="transfer">
									<label class="sr-only" for="heir-{o.id}"
										>{t('acct.delete.newOwner', { org: o.name })}</label
									>
									<select id="heir-{o.id}" class="input" bind:value={heir[o.id]}>
										<option value="">{t('acct.delete.chooseMember')}</option>
										{#each members[o.id] ?? [] as m (m.user_id)}
											<option value={m.user_id}>{m.email}</option>
										{/each}
									</select>
									<button
										type="button"
										class="btn"
										disabled={busy || !heir[o.id]}
										onclick={() => transfer(o)}>{t('acct.delete.makeOwner')}</button
									>
								</span>
							</li>
						{/each}
					</ul>
				{:else}
					{#if plan.deleted_with_account.length > 0}
						<p class="warn-line">{t('acct.delete.goes')}</p>
						<ul class="orgs">
							{#each plan.deleted_with_account as o (o.id)}<li>{orgLine(o)}</li>{/each}
						</ul>
						<label class="toggle ack">
							<input type="checkbox" bind:checked={ack} />
							<span>{t('acct.delete.ack')}</span>
						</label>
					{/if}
					{#if plan.kept.length > 0}
						<p class="note">{t('acct.delete.kept')}</p>
						<ul class="orgs">
							{#each plan.kept as o (o.id)}<li>{o.name}</li>{/each}
						</ul>
					{/if}
					<div class="confirm-fields">
						<FormField id="del-email" label={t('acct.delete.typeEmail')}>
							<input
								id="del-email"
								class="input mono"
								autocomplete="off"
								placeholder={me.email}
								bind:value={typed}
							/>
						</FormField>
						{#if plan.mfa_required}
							<FormField
								id="del-code"
								label={t('acct.delete.code')}
								hint={t('acct.delete.codeHint')}
							>
								<input
									id="del-code"
									class="input mono"
									autocomplete="one-time-code"
									maxlength="32"
									bind:value={code}
									aria-describedby={describedBy('del-code', 'hint', null)}
								/>
							</FormField>
						{/if}
					</div>
				{/if}
				<div class="actions">
					<button type="button" class="btn" disabled={busy} onclick={() => (open = false)}
						>{t('common.cancel')}</button
					>
					<button
						type="button"
						class="btn btn-danger"
						disabled={busy || status !== 'ready'}
						onclick={remove}>{t('acct.delete.confirm')}</button
					>
				</div>
			{/if}
		</div>
		{#if error}<p class="error small" role="alert">{error}</p>{/if}
	</section>
{/if}

<style>
	.row {
		display: flex;
		align-items: center;
		gap: 14px;
		margin-bottom: 20px;
	}
	.row .btn {
		flex: none;
	}
	.danger {
		display: flex;
		flex-direction: column;
		align-items: flex-start;
		gap: 10px;
		padding: 14px 16px;
		border-left: 3px solid var(--block);
	}
	.danger h3 {
		margin: 0;
		color: var(--block-text);
	}
	.danger .note {
		margin: 0;
	}
	.warn-line {
		margin: 4px 0 0;
		font-size: var(--text-sm);
		color: var(--ink);
	}
	.orgs {
		margin: 0;
		padding-left: 18px;
		font-size: var(--text-sm);
		display: flex;
		flex-direction: column;
		gap: 8px;
		align-self: stretch;
	}
	.orgs li {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
	}
	.transfer {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.transfer select {
		width: 260px;
	}
	.ack {
		font-weight: 500;
	}
	.confirm-fields {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 320px));
		gap: 0 16px;
		margin-top: 6px;
	}
	.actions {
		display: flex;
		gap: 8px;
	}
</style>
