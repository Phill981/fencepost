<script lang="ts">
	import { onDestroy } from 'svelte';
	import { page } from '$app/state';
	import DataTable from '$lib/admin/DataTable.svelte';
	import { AdminError, admin, type BroadcastDetail } from '$lib/admin/api';
	import { count, pct, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtDateTime } from '$lib/utils/format';

	const id = page.params.id ?? '';
	let b = $state<BroadcastDetail | null>(null);
	let error = $state('');
	let busy = $state(false);

	async function refresh() {
		try {
			b = await load(admin.broadcast(id));
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
		}
	}
	void refresh();
	// Progress while it runs.
	const timer = setInterval(() => {
		if (b && (b.status === 'queued' || b.status === 'running')) void refresh();
	}, 3000);
	onDestroy(() => clearInterval(timer));

	async function act(action: 'retry' | 'pause' | 'resume') {
		busy = true;
		error = '';
		try {
			await load(admin.broadcastAction(id, action));
			await refresh();
		} catch (e) {
			error = e instanceof AdminError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}

	type Rec = BroadcastDetail['recipients'][number];
	const columns: Column<Rec>[] = [
		{ key: 'email', label: t('admin.email'), value: (r) => r.email },
		{ key: 'locale', label: t('admin.language'), value: (r) => r.locale },
		{ key: 'status', label: t('admin.status'), value: (r) => r.status },
		{ key: 'attempts', label: t('admin.attempts'), value: (r) => r.attempts, numeric: true },
		{ key: 'sent', label: t('admin.sentAt'), value: (r) => r.sent_at },
		{ key: 'error', label: t('admin.error'), value: (r) => r.error }
	];
	const done = $derived(b?.counts ? b.counts.sent + b.counts.failed : 0);
</script>

<svelte:head><title>{t('admin.navBroadcasts')} — {t('admin.title')}</title></svelte:head>

<p class="note-line"><a href="/admin/broadcasts">{t('admin.navBroadcasts')}</a></p>
{#if error}<p role="alert">{error}</p>{/if}
{#if b}
	<div class="head-row">
		<h1 class="page-title">{b.document} · <span class="mono">{b.version}</span></h1>
		<div class="actions">
			<span class="badge" data-testid="broadcast-status">{b.status}</span>
			{#if b.status === 'queued' || b.status === 'running'}
				<button class="btn" disabled={busy} onclick={() => act('pause')}>{t('admin.pause')}</button>
			{:else if b.status === 'paused'}
				<button class="btn" disabled={busy} onclick={() => act('resume')}
					>{t('admin.resume')}</button
				>
			{/if}
			<button class="btn" disabled={busy || !b.counts?.failed} onclick={() => act('retry')}
				>{t('admin.retryFailed')}</button
			>
		</div>
	</div>
	<section class="panel section">
		<dl class="kv">
			<dt>{t('admin.audience')}</dt>
			<dd>{b.audience === 'owners' ? t('admin.audienceOwners') : t('admin.audienceAll')}</dd>
			<dt>{t('admin.progress')}</dt>
			<dd>
				<progress max={b.total || 1} value={done}></progress>
				{count(done)} / {count(b.total)} ({pct(b.total ? (100 * done) / b.total : 100)})
			</dd>
			<dt>{t('admin.sent')}</dt>
			<dd class="mono">{count(b.counts?.sent)}</dd>
			<dt>{t('admin.failed')}</dt>
			<dd class="mono">{count(b.counts?.failed)}</dd>
			<dt>{t('admin.pending')}</dt>
			<dd class="mono">{count((b.counts?.pending ?? 0) + (b.counts?.sending ?? 0))}</dd>
			<dt>{t('admin.createdBy')}</dt>
			<dd>{b.created_by} · {fmtDateTime(b.created_at)}</dd>
			<dt>{t('admin.finished')}</dt>
			<dd>{b.finished_at ? fmtDateTime(b.finished_at) : '—'}</dd>
		</dl>
	</section>
	<section class="panel section">
		<h2>{t('admin.recipients')}</h2>
		<DataTable
			{columns}
			rows={b.recipients}
			name={`broadcast-${b.id}`}
			label={t('admin.recipients')}
			key={(r) => r.id}
		>
			{#snippet cell(r, c)}
				{#if c.key === 'email'}<a href={`/admin/users/${r.user_id}`}>{r.email}</a>
				{:else if c.key === 'sent'}{r.sent_at ? fmtDateTime(r.sent_at) : '—'}
				{:else}{c.value(r) ?? ''}{/if}
			{/snippet}
		</DataTable>
	</section>
{/if}
