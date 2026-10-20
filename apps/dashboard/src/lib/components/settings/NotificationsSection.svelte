<script lang="ts">
	import { ApiError, auth } from '$lib/api/auth';
	import { accountApi, type NotificationKind, type NotificationPrefs } from '$lib/api/account';
	import { session } from '$lib/auth/session.svelte';
	import { toast } from '$lib/toast.svelte';
	import { fmtDate } from '$lib/utils/format';
	import { t, type MessageKey } from '$lib/i18n';

	/* Settings → Notifications: the all-notifications switch (what the
	   one-click unsubscribe in an email turns off), one switch per kind
	   (enforced where the control plane sends), the newsletter opt-in. */
	const GROUP_ORDER = ['alerts', 'scans', 'reports', 'billing'] as const;

	let prefs: NotificationPrefs | null = $state(null);
	let error = $state('');
	let busy = $state(false);
	const me = $derived(session.me);

	async function load() {
		try {
			prefs = await accountApi.notifications();
			error = '';
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('acct.notif.loadFailed');
		}
	}

	$effect(() => {
		void load();
	});

	async function save(patch: {
		all?: boolean;
		kinds?: Partial<Record<NotificationKind, boolean>>;
	}) {
		busy = true;
		error = '';
		try {
			prefs = await accountApi.saveNotifications(patch);
			if (session.me && patch.all !== undefined)
				session.me = { ...session.me, notification_emails: prefs.all_enabled };
			toast(t('acct.notif.saved'));
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
			await load();
		} finally {
			busy = false;
		}
	}

	async function saveNewsletter(on: boolean) {
		busy = true;
		error = '';
		try {
			session.me = await auth.updateProfile({ marketing_opt_in: on });
			toast(t('profile.saved'));
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	const groupLabel = (g: string) => t(`acct.notif.group.${g}` as MessageKey);
	const groupHint = (g: string) => t(`acct.notif.hint.${g}` as MessageKey);
	const kindLabel = (k: string) => t(`acct.notif.kind.${k}` as MessageKey);
</script>

<section
	class="col-span-12 panel section acct"
	id="notifications"
	aria-labelledby="settings-notifications"
>
	<header class="acct-head">
		<div class="grow">
			<h2 id="settings-notifications">{t('acct.notif.title')}</h2>
			<p class="muted lede">{t('acct.notif.lede')}</p>
		</div>
	</header>

	{#if prefs}
		<label class="toggle master">
			<input
				class="switch"
				type="checkbox"
				checked={prefs.all_enabled}
				disabled={busy}
				onchange={(e) => save({ all: e.currentTarget.checked })}
				aria-describedby="nt-all-note"
			/>
			<span>
				{t('acct.notif.all')}
				<span class="note" id="nt-all-note">{t('acct.notif.allHint')}</span>
			</span>
		</label>

		<div class="groups">
			{#each GROUP_ORDER as g (g)}
				{@const kinds = prefs.groups[g] ?? []}
				{#if kinds.length > 0}
					<fieldset class="group" disabled={!prefs.all_enabled || busy}>
						<legend>{groupLabel(g)}</legend>
						<p class="note">{groupHint(g)}</p>
						{#each kinds as k (k)}
							<label class="toggle">
								<input
									class="switch"
									type="checkbox"
									checked={prefs.all_enabled && prefs.kinds[k]}
									onchange={(e) => save({ kinds: { [k]: e.currentTarget.checked } })}
								/>
								<span>{kindLabel(k)}</span>
							</label>
						{/each}
					</fieldset>
				{/if}
			{/each}
		</div>

		<div class="mandatory panel-inset">
			<span class="badge badge-ink">{t('acct.notif.mandatory')}</span>
			<span class="note">{t('acct.notif.mandatoryList')}</span>
		</div>
	{:else if !error}
		<p class="muted" role="status">{t('common.loading')}</p>
	{/if}

	{#if me}
		<h3 class="subhead">{t('acct.notif.newsletter')}</h3>
		<label class="toggle">
			<input
				class="switch"
				type="checkbox"
				checked={!!me.marketing_opt_in}
				disabled={busy}
				onchange={(e) => saveNewsletter(e.currentTarget.checked)}
				aria-describedby="nt-news-note"
			/>
			<span>
				{t('profile.newsletter')}
				<span class="note" id="nt-news-note">
					{#if me.marketing_opt_in && me.marketing_opt_in_at}
						{t('profile.newsletterOn', { date: fmtDate(me.marketing_opt_in_at) })}
					{:else if me.marketing_opt_in_at}
						{t('profile.newsletterOffSince', { date: fmtDate(me.marketing_opt_in_at) })}
					{:else}
						{t('profile.newsletterOff')}
					{/if}
				</span>
			</span>
		</label>
	{/if}
	{#if error}<p class="error small" role="alert">{error}</p>{/if}
</section>

<style>
	.master {
		padding-bottom: 16px;
		border-bottom: 1px solid var(--border);
	}
	.groups {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 20px;
		margin-top: 16px;
	}
	.group {
		display: flex;
		flex-direction: column;
		gap: 10px;
		min-width: 0;
		margin: 0;
		padding: 0;
		border: none;
	}
	legend {
		padding: 0;
		margin-bottom: 2px;
		font-size: var(--text-sm);
		font-weight: 600;
	}
	.group .note {
		margin: 0 0 4px;
	}
	.group .toggle {
		font-weight: 400;
	}
	.mandatory {
		display: flex;
		align-items: center;
		gap: 12px;
		margin-top: 18px;
		padding: 10px 12px;
	}
	.mandatory .badge {
		flex: none;
	}
</style>
