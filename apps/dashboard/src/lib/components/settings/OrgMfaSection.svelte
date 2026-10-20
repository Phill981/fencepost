<script lang="ts">
	import ConfirmLine from '$lib/components/ConfirmLine.svelte';
	import { errorText } from '$lib/api/request';
	import { teamApi } from '$lib/api/team';
	import { session } from '$lib/auth/session.svelte';
	import { t } from '$lib/i18n';
	import type { Member, MfaGraceDays, OrgSettings } from '$lib/types';
	import { fmtDateTime } from '$lib/utils/format';

	/* Settings → Organization: require two-factor for every member
	   (PUT /org/mfa-requirement, apps/control services/org_mfa.py). Owners only;
	   the owner needs two-factor on their own account first. */
	let {
		org,
		members,
		isOwner,
		onchange
	}: {
		org: OrgSettings | null;
		members: Member[];
		isOwner: boolean;
		onchange: (org: OrgSettings) => void;
	} = $props();

	const GRACE: MfaGraceDays[] = [0, 7, 14];
	const graceLabel = (d: MfaGraceDays) =>
		d === 0 ? t('orgmfa.graceNone') : t('orgmfa.graceDays', { count: d });

	let grace: MfaGraceDays = $state(7);
	let confirming: 'on' | 'off' | null = $state(null);
	let busy = $state(false);
	let error = $state('');

	const required = $derived(Boolean(org?.mfaRequired));
	const ownMfa = $derived(Boolean(session.me?.mfa_enabled));
	const without = $derived(members.filter((m) => m.mfaEnabled === false).length);
	const deadlinePassed = $derived(
		Boolean(org?.mfaDeadline) && Date.parse(org?.mfaDeadline ?? '') <= Date.now()
	);

	$effect(() => {
		if (org?.mfaRequired) grace = org.mfaGraceDays ?? 0;
	});

	async function save(on: boolean) {
		confirming = null;
		busy = true;
		error = '';
		try {
			onchange(await teamApi.setMfaRequirement(on, grace));
		} catch (e) {
			error = errorText(e, t('orgmfa.failed'));
		} finally {
			busy = false;
		}
	}
</script>

<section
	class="col-span-12 panel section anchor"
	id="require-mfa"
	aria-labelledby="settings-require-mfa"
	data-testid="org-mfa-section"
>
	<h2 id="settings-require-mfa">{t('orgmfa.title')}</h2>
	<p class="muted small">{t('orgmfa.intro')}</p>
	{#if !org}
		<p class="muted" role="status">{t('common.loading')}</p>
	{:else}
		<p class="status" role="status">
			{#if required}
				<span class="pill on">{t('orgmfa.on')}</span>
				{#if deadlinePassed}
					{t('orgmfa.enforced')}
				{:else}
					{t('orgmfa.graceUntil', { date: fmtDateTime(org.mfaDeadline ?? '') })}
				{/if}
			{:else}
				<span class="pill">{t('orgmfa.off')}</span>
				{t('orgmfa.offBody')}
			{/if}
		</p>
		{#if members.length > 0}
			<p class="muted small">
				{without === 0 ? t('orgmfa.allHave') : t('orgmfa.without', { count: without })}
			</p>
		{/if}

		{#if isOwner}
			<div class="row">
				<label class="field">
					<small>{t('orgmfa.grace')}</small>
					<select class="input" bind:value={grace} disabled={busy || (!required && !ownMfa)}>
						{#each GRACE as d (d)}<option value={d}>{graceLabel(d)}</option>{/each}
					</select>
				</label>
				{#if required}
					{#if grace !== (org.mfaGraceDays ?? 0)}
						<button class="btn" disabled={busy} onclick={() => save(true)}
							>{t('orgmfa.changeGrace')}</button
						>
					{/if}
					<button class="btn btn-danger" disabled={busy} onclick={() => (confirming = 'off')}
						>{t('orgmfa.turnOff')}</button
					>
				{:else}
					<button
						class="btn btn-primary"
						disabled={busy || !ownMfa}
						title={ownMfa ? undefined : t('orgmfa.ownFirst')}
						onclick={() => (confirming = 'on')}>{t('orgmfa.turnOn')}</button
					>
				{/if}
			</div>
			{#if !ownMfa && !required}
				<p class="muted small">
					{t('orgmfa.ownFirst')} <a href="#two-factor">{t('orgmfa.ownFirstLink')}</a>
				</p>
			{/if}
			{#if confirming === 'on'}
				<ConfirmLine
					summary={grace === 0
						? t('orgmfa.confirmNow', { count: without })
						: t('orgmfa.confirmGrace', { count: without, days: grace })}
					confirmLabel={t('orgmfa.turnOn')}
					onconfirm={() => save(true)}
					oncancel={() => (confirming = null)}
				/>
			{:else if confirming === 'off'}
				<ConfirmLine
					summary={t('orgmfa.confirmOff')}
					confirmLabel={t('orgmfa.turnOff')}
					danger
					onconfirm={() => save(false)}
					oncancel={() => (confirming = null)}
				/>
			{/if}
		{:else}
			<p class="muted small">{t('orgmfa.ownersOnly')}</p>
		{/if}
		{#if error}<p class="error small" role="alert">{error}</p>{/if}
		<p class="muted small">{t('orgmfa.tokens')}</p>
	{/if}
</section>

<style>
	.row {
		display: flex;
		align-items: flex-end;
		gap: 8px;
		margin: 12px 0 8px;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.status {
		display: flex;
		align-items: center;
		gap: 8px;
		margin: 8px 0 4px;
	}
	.pill {
		font-family: var(--font-mono);
		font-size: var(--text-xs);
		padding: 2px 8px;
		border-radius: var(--radius-pill);
		background: var(--bg-inset);
		color: var(--ink-2);
	}
	.pill.on {
		background: var(--accent-tint);
		color: var(--accent-text);
	}
</style>
