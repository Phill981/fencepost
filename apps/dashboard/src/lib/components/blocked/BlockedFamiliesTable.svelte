<script lang="ts">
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

	const OPTION_LABEL: Record<OverrideAction, string> = {
		allow: 'Allow',
		limit: 'Limit',
		block: 'Block',
		clear: 'Clear override'
	};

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

<div class="panel-inset" style="overflow-x: auto;">
	<table class="data">
		<thead>
			<tr>
				<th>Family</th>
				<th>Operator</th>
				<th>Why</th>
				<th>Action</th>
				<th class="num">Blocked</th>
				<th class="num">Limited</th>
				<th>Volume</th>
				<th>Last seen</th>
				<th>Override</th>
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
							aria-label={`${fmtNum(f.blockedCount)} blocked, ${fmtNum(f.limitedCount)} limited`}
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
							aria-label={`Override for ${f.id}`}
							value=""
							onchange={(e) => pick(f, e)}
						>
							<option value="" disabled>change…</option>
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
		{fmtNum(families.reduce((s, f) => s + f.blockedCount + f.limitedCount, 0))} requests blocked or limited
		in the selected range. An override applies site-wide and ships to SDKs within ~60 s; precedence: allowlist
		&gt; override &gt; route rule &gt; site default.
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
		color: var(--ink-2);
	}
	.bar {
		display: flex;
		width: 120px;
		height: 8px;
		background: var(--bg-panel);
		border-radius: 2px;
		overflow: hidden;
	}
	.bar-blocked {
		background: var(--block);
	}
	.bar-limited {
		background: var(--warn);
	}
	tr.pending-row td {
		background: var(--bg-panel);
	}
	.hint {
		padding: 8px 12px;
		margin: 0;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border-top: 1px solid var(--rule);
	}
</style>
