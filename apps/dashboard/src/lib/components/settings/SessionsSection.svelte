<script lang="ts">
	import { ApiError } from '$lib/api/auth';
	import { accountApi, type SessionRow } from '$lib/api/account';
	import { parseDevice } from '$lib/account/device';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import { toast } from '$lib/toast.svelte';
	import { fmtDateTime, timeAgo } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	/* Settings → Sessions: every live session of the account (device from
	   the UA family, the /24 or /48 it signed in from), sign out one or all
	   others. Signing out this one is the user menu's "Sign out". */
	let rows: SessionRow[] = $state([]);
	let loaded = $state(false);
	let error = $state('');
	let confirmingOthers = $state(false);
	let busy = $state(false);

	const others = $derived(rows.filter((r) => !r.current));

	async function load() {
		try {
			rows = await accountApi.sessions();
			error = '';
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('acct.sessions.loadFailed');
		} finally {
			loaded = true;
		}
	}

	$effect(() => {
		void load();
	});

	function device(r: SessionRow): string {
		const d = r.device ?? parseDevice(r.user_agent);
		return t('acct.sessions.deviceOn', {
			browser: d.browser ?? t('acct.sessions.unknownBrowser'),
			os: d.os ?? t('acct.sessions.unknownOs')
		});
	}

	async function revoke(r: SessionRow) {
		busy = true;
		error = '';
		try {
			await accountApi.revokeSession(r.id);
			rows = rows.filter((x) => x.id !== r.id);
			toast(t('acct.sessions.revokedOne'));
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	async function revokeOthers() {
		confirmingOthers = false;
		busy = true;
		error = '';
		try {
			const out = await accountApi.revokeOthers();
			rows = rows.filter((x) => x.current);
			toast(t('acct.sessions.revokedOthers', { count: out.revoked }));
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

<section class="col-span-12 panel section acct" id="sessions" aria-labelledby="settings-sessions">
	<header class="acct-head">
		<div class="grow">
			<h2 id="settings-sessions">{t('acct.sessions.title')}</h2>
			<p class="muted lede">{t('acct.sessions.lede')}</p>
		</div>
		<button
			type="button"
			class="btn"
			disabled={busy || others.length === 0}
			onclick={() => (confirmingOthers = true)}>{t('acct.sessions.revokeOthers')}</button
		>
	</header>
	{#if confirmingOthers}
		<div class="gap-b">
			<ConfirmLine
				summary={t('acct.sessions.revokeOthersSummary')}
				confirmLabel={t('acct.sessions.revokeOthers')}
				danger
				onconfirm={revokeOthers}
				oncancel={() => (confirmingOthers = false)}
			/>
		</div>
	{/if}
	{#if !loaded}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:else if rows.length > 0}
		<div class="panel-inset">
			<table class="data">
				<thead>
					<tr>
						<th>{t('acct.sessions.device')}</th>
						<th>{t('acct.sessions.network')}</th>
						<th>{t('acct.sessions.signedIn')}</th>
						<th>{t('acct.sessions.lastActive')}</th>
						<th><span class="sr-only">{t('settings.actions')}</span></th>
					</tr>
				</thead>
				<tbody>
					{#each rows as r (r.id)}
						<tr>
							<td>
								{device(r)}
								{#if r.current}<span class="badge badge-allow">{t('acct.sessions.current')}</span
									>{/if}
							</td>
							<td class="mono">{r.ip_prefix ?? '—'}</td>
							<td class="mono">{fmtDateTime(r.created_at)}</td>
							<td class="mono" title={fmtDateTime(r.last_seen_at)}>{timeAgo(r.last_seen_at)}</td>
							<td class="actions-cell">
								{#if !r.current}
									<button
										type="button"
										class="btn btn-sm"
										disabled={busy}
										aria-label={t('acct.sessions.revokeAria', {
											device: device(r),
											when: timeAgo(r.last_seen_at)
										})}
										onclick={() => revoke(r)}>{t('acct.sessions.revoke')}</button
									>
								{/if}
							</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		<p class="note gap-t">
			{others.length === 0 ? t('acct.sessions.onlyThis') : ''}
			{t('acct.sessions.networkHint')}
		</p>
	{/if}
	{#if error}<p class="error small" role="alert">{error}</p>{/if}
</section>

<style>
	.badge {
		margin-left: 8px;
	}
	.actions-cell {
		text-align: right;
		width: 1%;
	}
	.gap-b {
		margin-bottom: 12px;
	}
	.gap-t {
		margin-top: 10px;
	}
</style>
