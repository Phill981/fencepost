<script lang="ts">
	import { t } from '$lib/i18n';
	import { ACTION_LABELS, VERDICT_LABELS, type Action, type Verdict } from '$lib/types';

	let {
		action,
		verdict,
		wouldHave = false
	}: { action?: Action; verdict?: Verdict; wouldHave?: boolean } = $props();

	const cls = $derived.by(() => {
		if (action) {
			if (action === 'allow') return 'badge-allow';
			if (action === 'block') return 'badge-block';
			return 'badge-warn'; // limit / cache / tarpit
		}
		if (verdict === 'human') return 'badge-ink';
		if (verdict === 'verified_search' || verdict === 'verified_ai_crawler') return 'badge-allow';
		if (verdict === 'unverified_automation') return 'badge-warn';
		return '';
	});

	const text = $derived(
		action ? ACTION_LABELS[action] : verdict ? (VERDICT_LABELS[verdict] ?? verdict) : ''
	);
</script>

<span class="badge {cls}" class:monitor={wouldHave}
	>{text}{#if wouldHave}&nbsp;<em class="would-have">{t('common.wouldHave')}</em>{/if}</span
>
