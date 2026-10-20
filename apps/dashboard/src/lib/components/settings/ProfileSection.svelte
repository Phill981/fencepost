<script lang="ts">
	import { ApiError, auth } from '$lib/api/auth';
	import { session } from '$lib/auth/session.svelte';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { JOB_ROLES, ROLE_LABEL, type JobRole } from '$lib/signup/options';
	import { nameProblem } from '$lib/signup/validate';
	import { fmtDate } from '$lib/utils/format';
	import { t } from '$lib/i18n';

	/* Settings → Profile: names, role, newsletter (with its timestamp) and
	   notification emails (the one-click unsubscribe's counterpart). */
	const me = $derived(session.me);
	let firstName = $state(session.me?.first_name ?? '');
	let lastName = $state(session.me?.last_name ?? '');
	let role: JobRole | '' = $state((session.me?.job_role as JobRole | null) ?? '');
	let busy = $state(false);
	let saved = $state('');
	let error = $state('');

	const errors = $derived({
		first: nameProblem(firstName) ? t('reg.err.nameRequired', { field: t('reg.firstName') }) : null,
		last: nameProblem(lastName) ? t('reg.err.nameRequired', { field: t('reg.lastName') }) : null
	});

	async function save(patch: Parameters<typeof auth.updateProfile>[0], note: string) {
		busy = true;
		error = '';
		saved = '';
		try {
			session.me = await auth.updateProfile(patch);
			saved = note;
		} catch (e) {
			error = e instanceof ApiError ? e.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	function submit(e: SubmitEvent) {
		e.preventDefault();
		if (errors.first || errors.last) return;
		void save(
			{
				first_name: firstName.trim(),
				last_name: lastName.trim(),
				...(role ? { job_role: role } : {})
			},
			t('profile.saved')
		);
	}
</script>

{#if me}
	<section class="col-span-12 panel section profile" aria-labelledby="settings-profile">
		<div class="head">
			<div>
				<h2 id="settings-profile">{t('profile.title')}</h2>
				<p class="muted">{t('profile.lede')}</p>
			</div>
			{#if me.is_admin}<span class="badge badge-ink">{t('profile.admin')}</span>{/if}
		</div>
		<form class="grid-form" onsubmit={submit} novalidate>
			<FormField id="pf-first" label={t('reg.firstName')} error={errors.first}>
				<input
					id="pf-first"
					class="input"
					autocomplete="given-name"
					maxlength="100"
					bind:value={firstName}
					aria-invalid={!!errors.first}
					aria-describedby={describedBy('pf-first', null, errors.first)}
				/>
			</FormField>
			<FormField id="pf-last" label={t('reg.lastName')} error={errors.last}>
				<input
					id="pf-last"
					class="input"
					autocomplete="family-name"
					maxlength="100"
					bind:value={lastName}
					aria-invalid={!!errors.last}
					aria-describedby={describedBy('pf-last', null, errors.last)}
				/>
			</FormField>
			<FormField id="pf-role" label={t('reg.role')}>
				<select id="pf-role" class="input" bind:value={role}>
					<option value="" disabled>{t('reg.err.role')}</option>
					{#each JOB_ROLES as r (r)}<option value={r}>{ROLE_LABEL[r]}</option>{/each}
				</select>
			</FormField>
			<FormField
				id="pf-email"
				label={t('profile.email')}
				hint={me.email_verified_at ? t('profile.verified') : null}
			>
				<input
					id="pf-email"
					class="input mono"
					value={me.email}
					readonly
					aria-describedby={describedBy('pf-email', me.email_verified_at, null)}
				/>
			</FormField>
			<div class="actions">
				<button class="btn btn-primary" type="submit" disabled={busy}>{t('profile.save')}</button>
			</div>
		</form>

		<div class="toggles">
			<label class="toggle">
				<input
					class="switch"
					type="checkbox"
					checked={!!me.marketing_opt_in}
					disabled={busy}
					onchange={(e) => save({ marketing_opt_in: e.currentTarget.checked }, t('profile.saved'))}
					aria-describedby="pf-news-note"
				/>
				<span>
					{t('profile.newsletter')}
					<span class="note" id="pf-news-note">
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
			<label class="toggle">
				<input
					class="switch"
					type="checkbox"
					checked={me.notification_emails !== false}
					disabled={busy}
					onchange={(e) =>
						save({ notification_emails: e.currentTarget.checked }, t('profile.saved'))}
					aria-describedby="pf-notif-note"
				/>
				<span>
					{t('profile.notifications')}
					<span class="note" id="pf-notif-note">{t('profile.notificationsHint')}</span>
				</span>
			</label>
		</div>
		<p class="status" role="status">{saved}</p>
		{#if error}<p class="error" role="alert">{error}</p>{/if}
	</section>
{/if}

<style>
	.head {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 12px;
		margin-bottom: 16px;
	}
	.head h2 {
		margin-bottom: 4px;
	}
	.grid-form {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 0 16px;
		align-items: start;
	}
	.actions {
		grid-column: 1 / -1;
	}
	.toggles {
		display: flex;
		flex-direction: column;
		gap: 12px;
		margin-top: 18px;
		padding-top: 16px;
		border-top: 1px solid var(--border);
	}
	.toggle {
		display: flex;
		gap: 12px;
		align-items: flex-start;
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.note {
		display: block;
		font-weight: 400;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.status {
		margin: 10px 0 0;
		font-size: var(--text-xs);
		color: var(--accent-text);
	}
	.status:empty {
		margin: 0;
	}
</style>
