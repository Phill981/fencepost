<script lang="ts">
	import DataTable from '$lib/admin/DataTable.svelte';
	import Unavailable from '$lib/admin/Unavailable.svelte';
	import { admin, type SystemInfo } from '$lib/admin/api';
	import { count, lag, type Column } from '$lib/admin/format';
	import { load } from '$lib/admin/state.svelte';
	import { t } from '$lib/i18n';
	import { fmtDateTime, fmtDec } from '$lib/utils/format';

	const data = load(admin.system());

	type Err = SystemInfo['errors'][number];
	const errColumns: Column<Err>[] = [
		{ key: 'at', label: t('admin.when'), value: (r) => r.at },
		{ key: 'level', label: t('admin.level'), value: (r) => r.level },
		{ key: 'logger', label: t('admin.logger'), value: (r) => r.logger },
		{ key: 'message', label: t('admin.message'), value: (r) => r.message }
	];
</script>

<svelte:head><title>{t('admin.navSystem')} — {t('admin.title')}</title></svelte:head>

<h1 class="page-title">{t('admin.navSystem')}</h1>

{#await data}
	<p class="muted" role="status">{t('admin.loading')}</p>
{:then s}
	<div class="grid-3">
		<section class="panel section">
			<h2>{t('admin.controlPlane')}</h2>
			<p><span class="badge badge-allow">{t('admin.ok')}</span></p>
			<p class="note-line">{t('admin.dbLatency', { ms: fmtDec(s.control.db_ms, 1) })}</p>
			<p class="note-line">
				{s.scheduler ? t('admin.schedulerOn') : t('admin.schedulerOff')}
			</p>
		</section>
		<section class="panel section">
			<h2>{t('admin.decideApi')}</h2>
			{#if !s.decide.available}
				<Unavailable reason={s.decide.reason} />
			{:else if s.decide.ok}
				<p><span class="badge badge-allow">{t('admin.ok')}</span></p>
				<p class="note-line">{t('admin.latency', { ms: fmtDec(s.decide.ms ?? 0, 1) })}</p>
			{:else}
				<p><span class="badge badge-block">{t('admin.down')}</span></p>
				<p class="note-line">{s.decide.error ?? s.decide.status}</p>
			{/if}
		</section>
		<section class="panel section">
			<h2>{t('admin.pipeline')}</h2>
			{#if !Array.isArray(s.pipeline)}
				<Unavailable reason={s.pipeline.reason} />
			{:else}
				<dl class="kv">
					{#each s.pipeline as p (p.region)}
						<dt>{p.region.toUpperCase()}</dt>
						<dd>
							{#if p.ok}
								{t('admin.lastEvent', { lag: lag(p.last_event_lag_s) })} · {t('admin.events24h', {
									n: count(p.events_24h ?? 0)
								})}
							{:else}<span class="badge badge-block">{t('admin.down')}</span> {p.error}{/if}
						</dd>
					{/each}
				</dl>
			{/if}
		</section>
	</div>

	<section class="panel section">
		<h2>{t('admin.broadcastQueue')}</h2>
		<dl class="kv">
			{#each Object.entries(s.broadcast_queue) as [status, n] (status)}
				<dt>{status}</dt>
				<dd class="mono">{count(n)}</dd>
			{:else}
				<dt>{t('admin.noBroadcasts')}</dt>
				<dd></dd>
			{/each}
		</dl>
	</section>

	<section class="panel section">
		<h2>{t('admin.recentErrors')}</h2>
		<p class="note-line">{t('admin.recentErrorsNote')}</p>
		<DataTable
			columns={errColumns}
			rows={s.errors}
			name="control-errors"
			label={t('admin.recentErrors')}
			key={(r) => r.at + r.message}
			sort={{ key: 'at', dir: 'desc' }}
		>
			{#snippet cell(row, c)}
				{#if c.key === 'at'}{fmtDateTime(row.at)}{:else if c.key === 'message'}<span
						class="mono msg">{row.message}</span
					>{:else}{c.value(row)}{/if}
			{/snippet}
		</DataTable>
	</section>
{:catch e}
	<p role="alert">{e.message}</p>
{/await}

<style>
	.msg {
		white-space: pre-wrap;
		word-break: break-word;
	}
</style>
