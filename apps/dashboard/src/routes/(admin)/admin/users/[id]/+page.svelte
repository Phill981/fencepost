<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import AuditTable from '$lib/admin/AuditTable.svelte';
	import DeleteFlow from '$lib/admin/DeleteFlow.svelte';
	import { AdminError, admin } from '$lib/admin/api';
	import { load, reload } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtDate, fmtDateTime } from '$lib/utils/format';

	const id = page.params.id ?? '';
	const data = load(admin.user(id));

	let note = $state('');
	let busy = $state(false);
	let message = $state('');
	let error = $state('');

	async function act(action: string, body: unknown = {}, done = t('admin.done')) {
		busy = true;
		error = '';
		message = '';
		try {
			await load(admin.userAction(id, action, body));
			message = done;
			setTimeout(reload, 600);
		} catch (e) {
			error = e instanceof AdminError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}
</script>

<svelte:head><title>{t('admin.navUsers')} — {t('admin.title')}</title></svelte:head>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then u}
	<div class="head-row">
		<div>
			<p class="note-line"><a href="/admin/users">{t('admin.navUsers')}</a></p>
			<h1 class="page-title">{u.email}</h1>
		</div>
		<div class="actions">
			{#if u.suspended}<span class="badge badge-block">{t('admin.suspended')}</span>{/if}
			{#if u.is_admin}<span class="badge badge-allow">{t('admin.isAdmin')}</span>{/if}
		</div>
	</div>

	<div class="grid-2">
		<section class="panel section">
			<h2>{t('admin.profile')}</h2>
			<dl class="kv">
				<dt>{t('admin.name')}</dt>
				<dd>{u.name ?? '—'}</dd>
				<dt>{t('admin.signedUp')}</dt>
				<dd>{fmtDateTime(u.created_at)}</dd>
				<dt>{t('admin.emailVerified')}</dt>
				<dd>{u.email_verified_at ? fmtDateTime(u.email_verified_at) : '—'}</dd>
				<dt>{t('admin.mfa')}</dt>
				<dd>{u.mfa_enabled ? t('admin.yes') : t('admin.no')}</dd>
				<dt>{t('admin.heardAbout')}</dt>
				<dd>{u.heard_about ?? '—'}</dd>
				<dt>{t('admin.pendingReaccept')}</dt>
				<dd>{u.pending_reaccept.length ? u.pending_reaccept.join(', ') : '—'}</dd>
			</dl>
		</section>
		<section class="panel section">
			<h2>{t('admin.actions')}</h2>
			<label class="field">
				<span>{t('admin.noteOptional')}</span>
				<input class="input" bind:value={note} maxlength="1000" />
			</label>
			<div class="btn-row">
				{#if u.suspended}
					<button class="btn" disabled={busy} onclick={() => act('unsuspend', { note })}
						>{t('admin.unsuspend')}</button
					>
				{:else}
					<button class="btn btn-danger" disabled={busy} onclick={() => act('suspend', { note })}
						>{t('admin.suspend')}</button
					>
				{/if}
				<button class="btn" disabled={busy} onclick={() => act('revoke-sessions')}
					>{t('admin.revokeSessions')}</button
				>
				<button class="btn" disabled={busy || u.suspended} onclick={() => act('resend-link')}
					>{t('admin.resendLink')}</button
				>
				<button class="btn" disabled={busy} onclick={() => act('admin', { is_admin: !u.is_admin })}
					>{u.is_admin ? t('admin.removeAdmin') : t('admin.makeAdmin')}</button
				>
			</div>
			{#if message}<p class="note-line" role="status">{message}</p>{/if}
			{#if error}<p role="alert">{error}</p>{/if}
			<DeleteFlow
				label={t('admin.deleteUser')}
				preview={() => admin.userAction(id, 'delete', {})}
				confirm={(token, extra) =>
					admin.userAction(id, 'delete', { confirm: token, delete_owned_orgs: extra })}
				extraLabel={t('admin.deleteOwnedOrgs')}
				ondone={() => goto('/admin/users')}
			/>
		</section>
	</div>

	<section class="panel section">
		<h2>{t('admin.orgs')}</h2>
		<table class="data">
			<thead
				><tr><th>{t('admin.name')}</th><th>{t('admin.role')}</th><th>{t('admin.plan')}</th></tr
				></thead
			>
			<tbody>
				{#each u.orgs as o (o.id)}
					<tr>
						<td
							><a href={`/admin/orgs/${o.id}`}>{o.name}</a>{#if o.suspended}
								<span class="badge badge-block">{t('admin.suspended')}</span>{/if}</td
						>
						<td>{o.role}</td>
						<td>{o.plan}</td>
					</tr>
				{:else}
					<tr><td colspan="3" class="muted">{t('admin.noRows')}</td></tr>
				{/each}
			</tbody>
		</table>
	</section>

	<div class="grid-2">
		<section class="panel section">
			<h2>{t('admin.consents')}</h2>
			<table class="data">
				<thead
					><tr
						><th>{t('admin.document')}</th><th>{t('admin.version')}</th><th>{t('admin.when')}</th
						><th>{t('admin.source')}</th></tr
					></thead
				>
				<tbody>
					{#each u.consents as c (c.document + c.version + c.accepted_at)}
						<tr>
							<td>{c.document}</td>
							<td class="mono">{c.version}</td>
							<td>{fmtDateTime(c.accepted_at)}</td>
							<td
								>{c.source}{#if c.ip_prefix}
									· <span class="mono">{c.ip_prefix}</span>{/if}</td
							>
						</tr>
					{:else}
						<tr><td colspan="4" class="muted">{t('admin.noConsents')}</td></tr>
					{/each}
				</tbody>
			</table>
		</section>
		<section class="panel section">
			<h2>{t('admin.sessions')}</h2>
			<table class="data">
				<thead
					><tr
						><th>{t('admin.lastSeen')}</th><th>{t('admin.device')}</th><th>{t('admin.mfa')}</th><th
							>{t('admin.status')}</th
						></tr
					></thead
				>
				<tbody>
					{#each u.sessions as s (s.id)}
						<tr>
							<td>{fmtDateTime(s.last_seen_at)}</td>
							<td class="ua">{s.user_agent ?? '—'}</td>
							<td>{s.mfa_verified_at ? fmtDate(s.mfa_verified_at) : '—'}</td>
							<td>{s.live ? t('admin.live') : t('admin.ended')}</td>
						</tr>
					{:else}
						<tr><td colspan="4" class="muted">{t('admin.noRows')}</td></tr>
					{/each}
				</tbody>
			</table>
		</section>
	</div>

	<section class="panel section">
		<h2>{t('admin.adminTrail')}</h2>
		<AuditTable rows={u.audit} name={`audit-${u.id}`} />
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
	.ua {
		max-width: 260px;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
