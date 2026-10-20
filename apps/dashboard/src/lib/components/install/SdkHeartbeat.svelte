<script lang="ts">
	import type { SdkHeartbeat } from '$lib/types';
	import { timeAgo } from '$lib/utils/format';
	import { t, type MessageKey } from '$lib/i18n';

	let {
		heartbeat,
		lastSeen = null,
		now = Date.now(),
		showAge = true
	}: {
		heartbeat: SdkHeartbeat;
		lastSeen?: string | null;
		now?: number;
		showAge?: boolean;
	} = $props();

	const LABEL: Record<SdkHeartbeat, MessageKey> = {
		ok: 'install.hbOk',
		stale: 'install.hbStale',
		never: 'install.hbNever'
	};
	const HINT: Record<SdkHeartbeat, MessageKey> = {
		ok: 'install.hbOkHint',
		stale: 'install.hbStaleHint',
		never: 'install.hbNeverHint'
	};
</script>

<span class="hb hb-{heartbeat}" title={t(HINT[heartbeat])} data-heartbeat={heartbeat}>
	<span class="dot" aria-hidden="true"></span>
	{t(LABEL[heartbeat])}
	{#if showAge && lastSeen}<span class="age">· {timeAgo(lastSeen, now)}</span>{/if}
</span>

<style>
	.hb {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		white-space: nowrap;
	}
	.dot {
		width: 8px;
		height: 8px;
		border-radius: 50%;
		flex: none;
	}
	.hb-ok .dot {
		background: var(--accent);
	}
	.hb-stale {
		color: var(--warn-text);
	}
	.hb-stale .dot {
		background: var(--warn);
	}
	.hb-never {
		color: var(--ink-2);
	}
	.hb-never .dot {
		background: transparent;
		border: 1px solid var(--ink-2);
	}
	.age {
		color: var(--ink-2);
	}
</style>
