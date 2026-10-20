<script lang="ts">
	import { ApiError, onboardingApi, type MeOrg } from '$lib/api/auth';
	import { session } from '$lib/auth/session.svelte';
	import ChoiceGroup from '$lib/components/auth/ChoiceGroup.svelte';
	import CountrySelect from '$lib/components/auth/CountrySelect.svelte';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { countryName } from '$lib/signup/countries';
	import {
		COMPANY_SIZES,
		GOALS,
		GOAL_LABEL,
		SIZE_LABEL,
		type CompanySize,
		type Goal
	} from '$lib/signup/options';
	import { websiteDomain } from '$lib/signup/validate';
	import { checkVat, hasVat, vatExample } from '$lib/signup/vat';
	import { toast } from '$lib/toast.svelte';
	import { i18n, t } from '$lib/i18n';

	/* Settings → Company for the org of the selected site: validated like
	   sign-up step 2 (the control plane re-checks every field). */
	let { orgId }: { orgId: string | null } = $props();
	const org: MeOrg | null = $derived(
		session.me?.orgs.find((o) => o.id === orgId) ?? session.me?.orgs[0] ?? null
	);
	const canEdit = $derived(org?.role === 'owner' || org?.role === 'admin');

	let name = $state('');
	let website = $state('');
	let country = $state('');
	let vat = $state('');
	let size: CompanySize | null = $state(null);
	let goals: Goal[] = $state([]);
	let loadedFor: string | null = null;

	function reset() {
		if (!org) return;
		name = org.name;
		website = org.website ?? '';
		country = org.country ?? '';
		vat = org.vat_id ?? '';
		size = (org.company_size as CompanySize | null) ?? null;
		goals = (org.primary_goals ?? []) as Goal[];
	}

	$effect(() => {
		if (!org || loadedFor === org.id) return;
		loadedFor = org.id;
		reset();
	});

	const dirty = $derived(
		!!org &&
			(name.trim() !== org.name ||
				website.trim() !== (org.website ?? '') ||
				country !== (org.country ?? '') ||
				vat.trim() !== (org.vat_id ?? '') ||
				size !== ((org.company_size as CompanySize | null) ?? null) ||
				[...goals].sort().join() !== [...(org.primary_goals ?? [])].sort().join())
	);

	const domain = $derived(websiteDomain(website));
	const vatOn = $derived(!!country && hasVat(country));
	const vatCheck = $derived(vatOn ? checkVat(country, vat) : null);
	const errors = $derived({
		name: name.trim() ? null : t('reg.err.companyRequired'),
		website: website.trim() && !domain ? t('reg.err.website') : null,
		vat:
			vatCheck && !vatCheck.ok
				? vatCheck.reason === 'other_country'
					? t('reg.err.vatOther')
					: t('reg.err.vatFormat', {
							country: countryName(country, i18n.locale),
							example: vatExample(country)
						})
				: null
	});

	let busy = $state(false);
	let error = $state('');

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		if (!org || errors.name || errors.website || errors.vat) return;
		busy = true;
		error = '';
		try {
			const out = await onboardingApi.updateOrg(org.id, {
				name: name.trim(),
				...(domain ? { website: domain } : {}),
				...(country ? { country } : {}),
				vat_id: vatOn && vatCheck?.ok ? (vatCheck.value ?? '') : '',
				...(size ? { company_size: size } : {}),
				primary_goals: goals
			});
			const target = session.me?.orgs.find((o) => o.id === out.id);
			if (target) Object.assign(target, out, { primary_goals: out.primary_goals ?? [] });
			reset();
			toast(t('company.saved'));
		} catch (err) {
			error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}
</script>

{#if org}
	<section class="col-span-12 panel section acct" id="company" aria-labelledby="settings-company">
		<header class="acct-head">
			<div class="grow">
				<h2 id="settings-company">{t('company.title')}</h2>
				<p class="muted lede">{canEdit ? t('company.lede') : t('company.readOnly')}</p>
			</div>
			{#if !canEdit}<span class="badge badge-ink">{t('acct.readOnly')}</span>{/if}
		</header>
		<form onsubmit={submit} novalidate>
			<fieldset disabled={!canEdit || busy}>
				<div class="cols">
					<FormField id="cs-name" label={t('reg.companyName')} error={errors.name}>
						<input
							id="cs-name"
							class="input"
							maxlength="200"
							bind:value={name}
							aria-invalid={!!errors.name}
							aria-describedby={describedBy('cs-name', null, errors.name)}
						/>
					</FormField>
					<FormField id="cs-website" label={t('reg.website')} error={errors.website}>
						<input
							id="cs-website"
							class="input mono"
							bind:value={website}
							aria-invalid={!!errors.website}
							aria-describedby={describedBy('cs-website', null, errors.website)}
						/>
					</FormField>
					<FormField id="cs-country" label={t('reg.country')}>
						<CountrySelect id="cs-country" bind:value={country} />
					</FormField>
					{#if vatOn}
						<FormField
							id="cs-vat"
							label={t('reg.vat')}
							optional
							hint={t('reg.vatHint', { example: vatExample(country) })}
							error={errors.vat}
						>
							<input
								id="cs-vat"
								class="input mono"
								maxlength="32"
								bind:value={vat}
								aria-invalid={!!errors.vat}
								aria-describedby={describedBy('cs-vat', 'hint', errors.vat)}
								placeholder={vatExample(country)}
							/>
						</FormField>
					{/if}
				</div>
				<ChoiceGroup
					name="cs-size"
					legend={t('reg.size')}
					options={COMPANY_SIZES.map((v) => ({ value: v, label: SIZE_LABEL[v] }))}
					bind:value={size}
				/>
				<ChoiceGroup
					name="cs-goals"
					legend={t('reg.goals')}
					multiple
					optional
					options={GOALS.map((v) => ({ value: v, label: GOAL_LABEL[v] }))}
					bind:values={goals}
				/>
				{#if canEdit}
					<div class="save-bar">
						{#if dirty}<span class="state" aria-live="polite">{t('acct.unsaved')}</span>{/if}
						<button type="button" class="btn" disabled={!dirty} onclick={reset}
							>{t('acct.discard')}</button
						>
						<button class="btn btn-primary" type="submit" disabled={!dirty}
							>{busy ? t('common.saving') : t('company.save')}</button
						>
					</div>
				{/if}
			</fieldset>
		</form>
		{#if error}<p class="error small" role="alert">{error}</p>{/if}
	</section>
{/if}

<style>
	fieldset {
		border: none;
		padding: 0;
		margin: 0;
		min-width: 0;
	}
	.cols {
		display: grid;
		grid-template-columns: repeat(4, minmax(0, 1fr));
		gap: 0 16px;
		align-items: start;
	}
</style>
