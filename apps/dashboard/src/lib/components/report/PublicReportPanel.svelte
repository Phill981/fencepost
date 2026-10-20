<script lang="ts">
	import {
		NEVER_PUBLIC,
		PUBLIC_FIELDS,
		hasControlPlane,
		shareApi,
		type CreatedShare,
		type ReportRange,
		type ReportShare
	} from '$lib/api/report';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import type { Site } from '$lib/types';
	import { ui } from '$lib/ui.svelte';
	import { t } from '$lib/i18n';
	import { fmtDate } from '$lib/utils/format';

	let { sites }: { sites: Site[] } = $props();

	const site = $derived(sites.find((s) => s.id === ui.siteId) ?? sites[0] ?? null);

	let share: ReportShare | null = $state(null);
	let created: CreatedShare | null = $state(null);
	let range: ReportRange = $state('7d');
	let showName = $state(true);
	let busy = $state(false);
	let error = $state('');
	let copied = $state(false);
	let confirmRevoke = $state(false);
	let loadedFor = $state('');

	$effect(() => {
		const id = site?.id;
		if (!id || id === loadedFor) return;
		loadedFor = id;
		created = null;
		error = '';
		shareApi
			.get(id)
			.then((s) => {
				share = s;
				if (s) {
					range = s.range;
					showName = s.showName;
				}
			})
			.catch(() => (error = t('share.loadFailed')));
	});

	async function run(fn: () => Promise<void>, failure: string) {
		busy = true;
		error = '';
		try {
			await fn();
		} catch {
			error = failure;
		} finally {
			busy = false;
		}
	}

	const create = () =>
		run(async () => {
			if (!site) return;
			created = await shareApi.create(site.id, range, showName);
			share = created.share;
			copied = false;
		}, t('share.createFailed'));

	const update = (patch: { range?: ReportRange; showName?: boolean }) =>
		run(async () => {
			if (!site || !share) return;
			share = await shareApi.update(site.id, patch);
		}, t('share.updateFailed'));

	const revoke = () =>
		run(async () => {
			if (!site) return;
			await shareApi.revoke(site.id);
			share = null;
			created = null;
			confirmRevoke = false;
		}, t('share.revokeFailed'));

	async function copy() {
		if (!created) return;
		try {
			await navigator.clipboard.writeText(created.url);
			copied = true;
		} catch {
			copied = false;
		}
	}
</script>

<section class="panel section">
	<h2>{t('share.title')}</h2>
	<p class="lede">
		{t('share.lede1')} <span class="mono">{site?.domain || site?.name || '—'}</span>{t(
			'share.lede2'
		)}
		{#if !hasControlPlane()}<span class="demo mono">{t('share.demo')}</span>{/if}
	</p>

	<div class="controls">
		<label class="field">
			<small>{t('share.period')}</small>
			<select
				class="input"
				bind:value={range}
				disabled={busy}
				onchange={() => share && update({ range })}
			>
				<option value="7d">{t('share.last7')}</option>
				<option value="30d">{t('share.last30')}</option>
			</select>
		</label>
		<label class="check">
			<input
				type="checkbox"
				bind:checked={showName}
				disabled={busy}
				onchange={() => share && update({ showName })}
			/>
			<span>{t('share.showName')} <span class="muted">{t('share.otherwise')}</span></span>
		</label>
	</div>

	{#if share}
		<div class="status panel-inset">
			<span class="dot" aria-hidden="true"></span>
			<span>
				{t('share.active')} · <span class="mono">/r/{share.prefix}</span> · {t('share.created')}
				<span class="mono">{fmtDate(share.createdAt)}</span>
			</span>
		</div>
	{/if}

	{#if created}
		<div class="minted">
			<input class="input mono" readonly value={created.url} aria-label={t('share.linkLabel')} />
			<button class="btn" onclick={copy}>{copied ? t('common.copied') : t('common.copy')}</button>
			<a
				class="btn"
				href={created.url}
				target="_blank"
				rel="noopener"
				aria-label={t('share.openNew')}>{t('share.open')}</a
			>
		</div>
		<p class="muted" role="status">{t('share.copyNow')}</p>
	{/if}

	<div class="actions">
		<button class="btn btn-primary" onclick={create} disabled={busy || !site}>
			{share ? t('share.createNew') : t('share.create')}
		</button>
		{#if share}
			<button class="btn btn-danger" onclick={() => (confirmRevoke = true)} disabled={busy}>
				{t('share.revoke')}
			</button>
		{/if}
	</div>
	{#if share && !created}
		<p class="muted">{t('share.newRevokes')}</p>
	{/if}
	{#if confirmRevoke}
		<ConfirmLine
			summary={t('share.revokeSummary')}
			confirmLabel={t('share.revoke')}
			danger
			onconfirm={revoke}
			oncancel={() => (confirmRevoke = false)}
		/>
	{/if}
	{#if error}<p class="error" role="alert">{error}</p>{/if}

	<div class="preview">
		<div>
			<h3>{t('share.public')}</h3>
			<ul>
				{#each PUBLIC_FIELDS as f (f)}<li>{f}</li>{/each}
			</ul>
		</div>
		<div>
			<h3>{t('share.neverShown')}</h3>
			<ul class="never">
				{#each NEVER_PUBLIC as f (f)}<li>{f}</li>{/each}
			</ul>
		</div>
	</div>
</section>

<style>
	.section h2 {
		margin-bottom: 8px;
	}
	.lede {
		font-size: var(--text-sm);
		color: var(--ink-2);
		margin: 0 0 12px;
	}
	.demo {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
	}
	.controls {
		display: flex;
		flex-wrap: wrap;
		align-items: flex-end;
		gap: 12px 24px;
		margin-bottom: 12px;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 2px;
		min-width: 180px;
	}
	.check {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		font-size: var(--text-sm);
		height: 28px;
	}
	.status {
		display: flex;
		align-items: center;
		gap: 8px;
		padding: 6px 10px;
		font-size: var(--text-sm);
		margin-bottom: 8px;
	}
	.dot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
		background: var(--accent);
	}
	.minted {
		display: flex;
		gap: 8px;
		margin-bottom: 4px;
	}
	.minted .input {
		flex: 1;
		min-width: 0;
	}
	.minted a {
		text-decoration: none;
	}
	.actions {
		display: flex;
		gap: 8px;
		margin: 8px 0;
	}
	.error {
		color: var(--block);
		font-size: var(--text-sm);
		margin: 8px 0 0;
	}
	.preview {
		display: grid;
		grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
		gap: var(--gutter);
		margin-top: 16px;
		padding-top: 12px;
		border-top: 1px solid var(--border);
	}
	.preview h3 {
		font-size: var(--text-xs);
		font-weight: 600;
		color: var(--ink-2);
		margin: 0 0 6px;
	}
	.preview ul {
		margin: 0;
		padding-left: 18px;
		font-size: var(--text-sm);
	}
	.preview li {
		margin-bottom: 4px;
	}
	.never li {
		color: var(--ink-2);
	}
	@media (max-width: 720px) {
		.preview {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
