<script lang="ts">
	import { siteHref } from '$lib/hosts';
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane, type Me } from '$lib/api/auth';
	import { loginHref, safeNext } from '$lib/auth/next';
	import AuthShell from '$lib/components/auth/AuthShell.svelte';
	import ChoiceGroup from '$lib/components/auth/ChoiceGroup.svelte';
	import CountrySelect from '$lib/components/auth/CountrySelect.svelte';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import SignupProgress from '$lib/components/auth/SignupProgress.svelte';
	import { parsePlan } from '$lib/onboarding/plan';
	import { countryName, suggestedRegion } from '$lib/signup/countries';
	import {
		COMPANY_SIZES,
		GOALS,
		GOAL_LABEL,
		JOB_ROLES,
		ROLE_LABEL,
		SIZE_LABEL,
		type CompanySize,
		type Goal,
		type JobRole
	} from '$lib/signup/options';
	import { checkVat, hasVat, vatExample } from '$lib/signup/vat';
	import { nameProblem, websiteDomain } from '$lib/signup/validate';
	import { i18n, t } from '$lib/i18n';

	/* Sign-up step 2: the company. Reached right after the link was opened
	   (the account exists, its org does not). Creates the org, starts the
	   trial and continues in the onboarding wizard (step 3). */
	const plan = $derived(parsePlan(page.url.searchParams.get('plan')));
	const after = $derived(
		page.url.searchParams.get('next') ? safeNext(page.url.searchParams.get('next')) : '/onboarding'
	);

	let phase: 'loading' | 'ready' | 'error' = $state('loading');
	let me = $state<Me | null>(null);
	let firstName = $state('');
	let lastName = $state('');
	let companyName = $state('');
	let website = $state('');
	let country = $state('');
	let vat = $state('');
	let role: JobRole | null = $state(null);
	let size: CompanySize | null = $state(null);
	let goals: Goal[] = $state([]);
	let heard = $state('');
	let accept = $state(false);
	let marketing = $state(false);
	let submitted = $state(false);
	let touched: Record<string, boolean> = $state({});
	let busy = $state(false);
	let error = $state('');
	let serverField: { field: string; message: string } | null = $state(null);
	let form: HTMLFormElement | undefined = $state();

	async function load() {
		phase = 'loading';
		if (!hasControlPlane()) {
			phase = 'error';
			return;
		}
		try {
			me = await auth.me();
		} catch {
			phase = 'error';
			return;
		}
		if (!me) {
			await goto(loginHref(page.url.pathname + page.url.search), { replaceState: true });
			return;
		}
		if (!me.needs_company && me.orgs.length > 0) {
			await goto(after, { replaceState: true });
			return;
		}
		firstName = me.first_name ?? '';
		lastName = me.last_name ?? '';
		phase = 'ready';
	}
	onMount(load);

	const askName = $derived(!!me && (!me.first_name || !me.last_name));
	const askConsent = $derived(!!me?.consent_missing);
	const domain = $derived(websiteDomain(website));
	const vatOn = $derived(!!country && hasVat(country));
	const vatCheck = $derived(vatOn ? checkVat(country, vat) : null);
	const region = $derived(country ? suggestedRegion(country) : null);
	const show = (f: string) => submitted || touched[f];

	const errors = $derived.by(() => {
		const out: Record<string, string | null> = {};
		if (askName) {
			for (const [key, value, label] of [
				['first_name', firstName, t('reg.firstName')],
				['last_name', lastName, t('reg.lastName')]
			] as const) {
				out[key] =
					show(key) && nameProblem(value) ? t('reg.err.nameRequired', { field: label }) : null;
			}
		}
		out.company_name =
			show('company_name') && nameProblem(companyName, 200) ? t('reg.err.companyRequired') : null;
		out.website = show('website') && !domain ? t('reg.err.website') : null;
		out.country = show('country') && !country ? t('reg.err.country') : null;
		out.vat_id =
			vatCheck && !vatCheck.ok && (show('vat_id') || vat.trim().length >= 6)
				? vatCheck.reason === 'other_country'
					? t('reg.err.vatOther')
					: t('reg.err.vatFormat', {
							country: countryName(country, i18n.locale),
							example: vatExample(country)
						})
				: null;
		out.job_role = submitted && !role ? t('reg.err.role') : null;
		out.company_size = submitted && !size ? t('reg.err.size') : null;
		out.accept_terms = askConsent && submitted && !accept ? t('reg.err.consent') : null;
		if (serverField && !out[serverField.field]) out[serverField.field] = serverField.message;
		return out;
	});

	const valid = $derived(
		(!askName || (!nameProblem(firstName) && !nameProblem(lastName))) &&
			!nameProblem(companyName, 200) &&
			!!domain &&
			!!country &&
			(!vatCheck || vatCheck.ok) &&
			!!role &&
			!!size &&
			(!askConsent || accept)
	);

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		submitted = true;
		error = '';
		serverField = null;
		if (!valid || !role || !size) {
			queueMicrotask(() => form?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
			return;
		}
		busy = true;
		try {
			const res = await auth.company({
				company_name: companyName.trim(),
				website: domain,
				country,
				vat_id: vatOn && vatCheck?.ok ? vatCheck.value : null,
				job_role: role,
				company_size: size,
				primary_goals: goals,
				heard_about: heard.trim() || null,
				...(plan ? { plan } : {}),
				...(askName ? { first_name: firstName.trim(), last_name: lastName.trim() } : {}),
				...(askConsent ? { accept_terms: accept, marketing_opt_in: marketing } : {})
			});
			await goto(after === '/onboarding' ? res.next : after, { replaceState: true });
		} catch (err) {
			if (err instanceof ApiError && err.field) {
				serverField = { field: err.field, message: err.message };
				queueMicrotask(() => form?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
			} else if (err instanceof ApiError && err.status === 409) {
				await goto('/onboarding', { replaceState: true });
			} else error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	async function signOut() {
		await auth.logout().catch(() => undefined);
		await goto('/login', { replaceState: true });
	}
</script>

<svelte:head>
	<title>{t('reg.companyTitle')} · Fencepost</title>
</svelte:head>

<AuthShell variant="company">
	<SignupProgress current={2} />
	<div class="panel form-card">
		{#if phase === 'loading'}
			<p class="lede" role="status">{t('onb.loading')}</p>
		{:else if phase === 'error'}
			<div role="alert">
				<h1>{t('onb.unavailable')}</h1>
				<p class="lede">{t('reg.companyLoadFailed')}</p>
				<button type="button" class="btn btn-primary" onclick={load}>{t('auth.tryAgain')}</button>
			</div>
		{:else if me}
			<h1>{t('reg.companyTitle')}</h1>
			<p class="lede">{t('reg.companyLede')}</p>
			<p class="who">
				{t('reg.signedInAs', { email: me.email })} · {t('reg.notYou')}
				<button type="button" class="link-btn" onclick={signOut}>{t('reg.signOut')}</button>
			</p>

			<form bind:this={form} onsubmit={submit} novalidate>
				{#if askName}
					<div class="row-2">
						<FormField id="co-first" label={t('reg.firstName')} error={errors.first_name}>
							<input
								id="co-first"
								class="input"
								autocomplete="given-name"
								maxlength="100"
								bind:value={firstName}
								onblur={() => (touched.first_name = true)}
								aria-invalid={!!errors.first_name}
								aria-describedby={describedBy('co-first', null, errors.first_name)}
							/>
						</FormField>
						<FormField id="co-last" label={t('reg.lastName')} error={errors.last_name}>
							<input
								id="co-last"
								class="input"
								autocomplete="family-name"
								maxlength="100"
								bind:value={lastName}
								onblur={() => (touched.last_name = true)}
								aria-invalid={!!errors.last_name}
								aria-describedby={describedBy('co-last', null, errors.last_name)}
							/>
						</FormField>
					</div>
				{/if}

				<FormField id="co-name" label={t('reg.companyName')} error={errors.company_name}>
					<input
						id="co-name"
						class="input"
						name="company_name"
						autocomplete="organization"
						maxlength="200"
						bind:value={companyName}
						onblur={() =>
							(touched.company_name = companyName.trim() !== '' || !!touched.company_name)}
						aria-invalid={!!errors.company_name}
						aria-describedby={describedBy('co-name', null, errors.company_name)}
						placeholder="Acme GmbH"
					/>
				</FormField>

				<FormField
					id="co-website"
					label={t('reg.website')}
					hint={domain && domain !== website.trim().toLowerCase()
						? t('reg.websiteAs', { domain })
						: t('reg.websiteHint')}
					error={errors.website}
				>
					<input
						id="co-website"
						class="input mono"
						name="website"
						inputmode="url"
						autocomplete="url"
						bind:value={website}
						onblur={() => (touched.website = website.trim() !== '' || !!touched.website)}
						aria-invalid={!!errors.website}
						aria-describedby={describedBy('co-website', 'hint', errors.website)}
						placeholder="example.com"
					/>
				</FormField>

				<div class="row-2">
					<FormField
						id="co-country"
						label={t('reg.country')}
						hint={region
							? t('reg.region', {
									region: region === 'us' ? t('reg.regionUs') : t('reg.regionEu')
								})
							: t('reg.countryHint')}
						error={errors.country}
					>
						<CountrySelect
							id="co-country"
							bind:value={country}
							invalid={!!errors.country}
							describedby={describedBy('co-country', 'hint', errors.country)}
							onchange={() => (touched.country = true)}
						/>
					</FormField>
					{#if vatOn}
						<FormField
							id="co-vat"
							label={t('reg.vat')}
							optional
							hint={vatCheck?.ok && vatCheck.value
								? t('reg.vatOk', { value: vatCheck.value })
								: t('reg.vatHint', { example: vatExample(country) })}
							error={errors.vat_id}
						>
							<input
								id="co-vat"
								class="input mono"
								name="vat_id"
								autocomplete="off"
								spellcheck="false"
								maxlength="32"
								bind:value={vat}
								onblur={() => (touched.vat_id = vat.trim() !== '')}
								aria-invalid={!!errors.vat_id}
								aria-describedby={describedBy('co-vat', 'hint', errors.vat_id)}
								placeholder={vatExample(country)}
							/>
						</FormField>
					{/if}
				</div>

				<ChoiceGroup
					name="job_role"
					legend={t('reg.role')}
					options={JOB_ROLES.map((v) => ({ value: v, label: ROLE_LABEL[v] }))}
					bind:value={role}
					error={errors.job_role}
				/>
				<ChoiceGroup
					name="company_size"
					legend={t('reg.size')}
					options={COMPANY_SIZES.map((v) => ({ value: v, label: SIZE_LABEL[v] }))}
					bind:value={size}
					error={errors.company_size}
				/>
				<ChoiceGroup
					name="primary_goals"
					legend={t('reg.goals')}
					multiple
					optional
					options={GOALS.map((v) => ({ value: v, label: GOAL_LABEL[v] }))}
					bind:values={goals}
				/>

				<FormField id="co-heard" label={t('reg.heard')} optional>
					<input
						id="co-heard"
						class="input"
						name="heard_about"
						maxlength="500"
						bind:value={heard}
						placeholder={t('reg.heardPlaceholder')}
					/>
				</FormField>

				{#if askConsent}
					<div class="consent">
						<label class="check">
							<input
								type="checkbox"
								name="accept_terms"
								bind:checked={accept}
								aria-invalid={!!errors.accept_terms}
								aria-describedby={errors.accept_terms ? 'co-terms-error' : undefined}
							/>
							<span>
								{t('auth.agree1')}
								<a href={siteHref('/legal/terms')} target="_blank" rel="noopener"
									>{t('auth.terms')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
								>
								{t('auth.agree2')}
								<a href={siteHref('/legal/privacy')} target="_blank" rel="noopener"
									>{t('auth.privacy')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
								>{t('auth.agree3')}
							</span>
						</label>
						<p class="terms-error" id="co-terms-error" aria-live="polite">
							{errors.accept_terms ?? ''}
						</p>
						<label class="check">
							<input type="checkbox" name="marketing_opt_in" bind:checked={marketing} />
							<span>{t('reg.newsletter')}</span>
						</label>
					</div>
				{/if}

				{#if submitted && !valid}<p class="sr-only" role="alert">{t('reg.checkFields')}</p>{/if}
				{#if error}<p class="error" role="alert">{error}</p>{/if}
				<button class="btn btn-primary btn-block" type="submit" disabled={busy}>
					{#if busy}<span class="spinner" aria-hidden="true"></span>{t('reg.saving')}{:else}{t(
							'reg.submitCompany'
						)}{/if}
				</button>
			</form>
		{/if}
	</div>
</AuthShell>

<style>
	.who {
		margin: -12px 0 22px;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.link-btn {
		font: inherit;
		color: var(--accent-text);
		background: none;
		border: none;
		padding: 0;
		text-decoration: underline;
		cursor: pointer;
	}
	.consent {
		display: flex;
		flex-direction: column;
		gap: 10px;
		margin: 4px 0 22px;
	}
	.terms-error {
		margin: -4px 0 0 26px;
		font-size: var(--text-xs);
		color: var(--block-text);
	}
	.terms-error:empty {
		margin: 0;
	}
</style>
