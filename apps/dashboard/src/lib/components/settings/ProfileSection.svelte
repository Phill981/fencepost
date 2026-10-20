<script lang="ts">
	import { ApiError, auth } from '$lib/api/auth';
	import { session } from '$lib/auth/session.svelte';
	import { initials } from '$lib/account/initials';
	import { browserZone } from '$lib/account/timezones';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { JOB_ROLES, ROLE_LABEL, type JobRole } from '$lib/signup/options';
	import { nameProblem } from '$lib/signup/validate';
	import { toast } from '$lib/toast.svelte';
	import { t } from '$lib/i18n';

	/* Settings → Profile: names, job role and how they heard of us. The email
	   address is changed in its own section (it needs a confirmation link). */
	const me = $derived(session.me);

	let firstName = $state('');
	let lastName = $state('');
	let role: JobRole | '' = $state('');
	let heard = $state('');
	let loadedFor: string | null = null;

	function reset() {
		firstName = session.me?.first_name ?? '';
		lastName = session.me?.last_name ?? '';
		role = (session.me?.job_role as JobRole | null) ?? '';
		heard = session.me?.heard_about ?? '';
	}

	$effect(() => {
		if (!me || loadedFor === me.id) return;
		loadedFor = me.id;
		reset();
	});

	let touched = $state(false);
	let busy = $state(false);
	let error = $state('');

	const errors = $derived({
		first:
			touched && nameProblem(firstName)
				? t('reg.err.nameRequired', { field: t('reg.firstName') })
				: null,
		last:
			touched && nameProblem(lastName)
				? t('reg.err.nameRequired', { field: t('reg.lastName') })
				: null
	});
	const dirty = $derived(
		!!me &&
			(firstName.trim() !== (me.first_name ?? '') ||
				lastName.trim() !== (me.last_name ?? '') ||
				role !== (me.job_role ?? '') ||
				heard.trim() !== (me.heard_about ?? ''))
	);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		touched = true;
		if (nameProblem(firstName) || nameProblem(lastName)) return;
		busy = true;
		error = '';
		try {
			session.me = await auth.updateProfile({
				first_name: firstName.trim(),
				last_name: lastName.trim(),
				...(role ? { job_role: role } : {}),
				heard_about: heard.trim(),
				// The first save also stores the browser's zone (Language and region).
				...(session.me?.timezone ? {} : { timezone: browserZone() })
			});
			reset();
			touched = false;
			toast(t('profile.saved'));
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

{#if me}
	<section class="col-span-12 panel section acct" id="profile" aria-labelledby="settings-profile">
		<header class="acct-head">
			<span class="avatar-lg" aria-hidden="true">{initials(me)}</span>
			<div class="grow">
				<h2 id="settings-profile">{t('profile.title')}</h2>
				<p class="muted lede">{t('profile.lede')} {t('acct.profile.avatarHint')}</p>
			</div>
			{#if me.is_admin}<span class="badge badge-ink">{t('profile.admin')}</span>{/if}
		</header>
		<form class="grid-form" onsubmit={submit} novalidate>
			<FormField id="pf-first" label={t('reg.firstName')} error={errors.first}>
				<input
					id="pf-first"
					class="input"
					autocomplete="given-name"
					maxlength="100"
					bind:value={firstName}
					onblur={() => (touched = true)}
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
					onblur={() => (touched = true)}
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
			<FormField id="pf-email" label={t('profile.email')} hint={t('acct.profile.emailHint')}>
				<input
					id="pf-email"
					class="input mono"
					value={me.email}
					readonly
					aria-describedby={describedBy('pf-email', 'hint', null)}
				/>
			</FormField>
			<div class="wide">
				<FormField id="pf-heard" label={t('reg.heard')} optional>
					<input
						id="pf-heard"
						class="input"
						maxlength="500"
						placeholder={t('reg.heardPlaceholder')}
						bind:value={heard}
					/>
				</FormField>
			</div>
			<div class="save-bar">
				{#if dirty}<span class="state" aria-live="polite">{t('acct.unsaved')}</span>{/if}
				<button type="button" class="btn" disabled={!dirty || busy} onclick={reset}
					>{t('acct.discard')}</button
				>
				<button class="btn btn-primary" type="submit" disabled={!dirty || busy}
					>{busy ? t('common.saving') : t('profile.save')}</button
				>
			</div>
		</form>
		{#if error}<p class="error small" role="alert">{error}</p>{/if}
	</section>
{/if}

<style>
	.grid-form {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 0 16px;
		align-items: start;
	}
	.wide {
		grid-column: 1 / -1;
	}
	.avatar-lg {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		flex: none;
		width: 48px;
		height: 48px;
		border-radius: 50%;
		font-size: 17px;
		font-weight: 600;
		letter-spacing: 0.02em;
		color: var(--accent-text);
		background: var(--accent-tint);
	}
</style>
