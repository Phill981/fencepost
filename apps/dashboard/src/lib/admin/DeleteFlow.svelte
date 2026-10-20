<script lang="ts">
	/* Two-step deletion through the existing data operations: the first click
	   asks the control plane what would go (and a confirmation token), the
	   second deletes with that token. */
	import { AdminError, type DeletePreview } from './api';
	import { t } from '$lib/i18n';
	import { fmtInt } from '$lib/utils/format';

	let {
		label,
		preview,
		confirm,
		extraLabel,
		ondone
	}: {
		label: string;
		preview: () => Promise<Record<string, unknown>>;
		confirm: (token: string, extra: boolean) => Promise<Record<string, unknown>>;
		extraLabel?: string;
		ondone: () => void;
	} = $props();

	let plan: DeletePreview | null = $state(null);
	let extra = $state(false);
	let busy = $state(false);
	let error = $state('');

	async function start() {
		busy = true;
		error = '';
		try {
			plan = (await preview()) as unknown as DeletePreview;
		} catch (e) {
			error = e instanceof AdminError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}

	async function go() {
		if (!plan) return;
		busy = true;
		error = '';
		try {
			await confirm(plan.confirm_token, extra);
			ondone();
		} catch (e) {
			error = e instanceof AdminError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}
</script>

<div class="delete">
	{#if !plan}
		<button class="btn btn-danger btn-sm" disabled={busy} onclick={start}>{label}…</button>
	{:else}
		<div class="panel-inset confirm" role="group" aria-label={label}>
			<strong>{t('admin.deleteWillRemove')}</strong>
			<ul>
				{#each Object.entries(plan.will_delete).filter(([, n]) => n > 0) as [table, n] (table)}
					<li><span class="mono">{table}</span>: {fmtInt(n)}</li>
				{/each}
			</ul>
			{#if plan.sole_owner_of?.length && extraLabel}
				<p class="note-line">
					{t('admin.soleOwnerOf', { orgs: plan.sole_owner_of.map((o) => o.name).join(', ') })}
				</p>
				<label class="check"><input type="checkbox" bind:checked={extra} /> {extraLabel}</label>
			{/if}
			<div class="row">
				<button class="btn btn-danger" disabled={busy} onclick={go}
					>{t('admin.deleteConfirm')}</button
				>
				<button class="btn btn-ghost" disabled={busy} onclick={() => (plan = null)}
					>{t('admin.cancel')}</button
				>
			</div>
		</div>
	{/if}
	{#if error}<p role="alert">{error}</p>{/if}
</div>

<style>
	.delete {
		margin-top: 16px;
		border-top: 1px solid var(--border);
		padding-top: 14px;
	}
	.confirm {
		padding: 12px 14px;
		border-left: 3px solid var(--block);
	}
	.confirm ul {
		margin: 6px 0 10px;
		padding-left: 18px;
		font-size: var(--text-sm);
	}
	.row {
		display: flex;
		gap: 8px;
		margin-top: 8px;
	}
	.check {
		display: flex;
		gap: 8px;
		align-items: center;
		font-size: var(--text-sm);
	}
</style>
