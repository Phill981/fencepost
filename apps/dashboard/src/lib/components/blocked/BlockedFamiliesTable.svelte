<script lang="ts">
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	/**
	 * Actively blocked/limited families with count bars, a plain-language
	 * explanation of which rule fires, and a one-click override dropdown.
	 * Every change goes behind the house ConfirmLine one-line summary.
	 */
	import {
		confirmSummary,
		OVERRIDE_ACTIONS,
		sourceLabel,
		type BlockedFamily,
		type OverrideAction
	} from '$lib/api/blocked';
	import Badge from '$lib/components/Badge.svelte';
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import type { TimeRange } from '$lib/types';
	import { fmtNum, timeAgo } from '$lib/utils/format';
	import { t } from '$lib/i18n';
	import { labelMap } from '$lib/i18n/translate';

	let {
		families,
		range,
		onaction
	}: {
		families: BlockedFamily[];
		range: TimeRange;
		onaction: (family: BlockedFamily, action: OverrideAction) => void;
	} = $props();

	let pending: { family: BlockedFamily; action: OverrideAction } | null = $state(null);

	const maxCount = $derived(Math.max(1, ...families.map((f) => f.blockedCount + f.limitedCount)));

	const OPTION_LABEL = labelMap<OverrideAction>({
		allow: 'blocked.opt.allow',
		limit: 'blocked.opt.limit',
		block: 'blocked.opt.block',
		clear: 'blocked.opt.clear'
	});

	function pick(f: BlockedFamily, e: Event) {
		const select = e.currentTarget as HTMLSelectElement;
		const action = select.value as OverrideAction;
		select.value = ''; // the dropdown is a verb picker, not a state display
		if (!action) return;
		pending = { family: f, action };
	}

	function confirm() {
		if (!pending) return;
		onaction(pending.family, pending.action);
		pending = null;
	}
</script>

{#if pending}
	<ConfirmLine
		summary={confirmSummary(pending.family, pending.action, range)}
		confirmLabel={OPTION_LABEL[pending.action]}
		danger={pending.action === 'block'}
		onconfirm={confirm}
		oncancel={() => (pending = null)}
	/>
{/if}

<div class="panel-inset" style="overflow-x: auto;" use:scrollRegion>
	<table class="data">
		<thead>
			<tr>
				<th>{t('blocked.colFamily')}</th>
				<th>{t('blocked.colOperator')}</th>
				<th>{t('blocked.colWhy')}</th>
				<th>{t('blocked.colAction')}</th>
				<th class="num">{t('blocked.colBlocked')}</th>
				<th class="num">{t('blocked.colLimited')}</th>
				<th>{t('blocked.colVolume')}</th>
				<th>{t('blocked.colLastSeen')}</th>
				<th>{t('blocked.colOverride')}</th>
			</tr>
		</thead>
		<tbody>
			{#each families as f (f.id)}
				<tr class:pending-row={pending?.family.id === f.id}>
					<td>
						<span class="mono">{f.name}</span>
						<span class="fam-id mono">{f.id}</span>
					</td>
					<td>{f.operator}</td>
					<td class="why">{sourceLabel(f)}</td>
					<td><Badge action={f.action} /></td>
					<td class="num">{fmtNum(f.blockedCount)}</td>
					<td class="num">{fmtNum(f.limitedCount)}</td>
					<td>
						<div
							class="bar"
							role="img"
							aria-label={t('blocked.barLabel', {
								blocked: fmtNum(f.blockedCount),
								limited: fmtNum(f.limitedCount)
							})}
						>
							{#if f.blockedCount > 0}
								<span class="bar-blocked" style:width={`${(f.blockedCount / maxCount) * 100}%`}
								></span>
							{/if}
							{#if f.limitedCount > 0}
								<span class="bar-limited" style:width={`${(f.limitedCount / maxCount) * 100}%`}
								></span>
							{/if}
						</div>
					</td>
					<td class="mono">{timeAgo(f.lastSeen)}</td>
					<td>
						<select
							class="input mono"
							aria-label={t('blocked.overrideFor', { id: f.id })}
							value=""
							onchange={(e) => pick(f, e)}
						>
							<option value="" disabled>{t('blocked.change')}</option>
							{#each OVERRIDE_ACTIONS as a (a)}
								<option value={a}>{OPTION_LABEL[a]}</option>
							{/each}
						</select>
					</td>
				</tr>
			{/each}
		</tbody>
	</table>
	<p class="hint">
		{t('blocked.hint', {
			n: fmtNum(families.reduce((s, f) => s + f.blockedCount + f.limitedCount, 0))
		})}
	</p>
</div>

<style>
	.fam-id {
		display: block;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.why {
		max-width: 300px;
		white-space: normal;
		line-height: 1.35;
		color: var(--ink-2);
	}
	.bar {
		display: flex;
		width: 120px;
		height: 6px;
		background: var(--bg-panel);
		border-radius: 3px;
		overflow: hidden;
	}
	.bar-blocked {
		background: var(--block);
	}
	.bar-limited {
		background: var(--warn);
	}
	tr.pending-row td {
		background: var(--accent-tint);
	}
	.hint {
		padding: 10px 14px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--border);
	}
</style>
