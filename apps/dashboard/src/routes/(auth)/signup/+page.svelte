<script lang="ts">
	import { siteHref } from '$lib/hosts';
	import { page } from '$app/state';
	import { ApiError, auth, hasControlPlane, type AuthConfig } from '$lib/api/auth';
	import { safeNext } from '$lib/auth/next';
	import AuthShell from '$lib/components/auth/AuthShell.svelte';
	import CheckInbox from '$lib/components/auth/CheckInbox.svelte';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import SignupProgress from '$lib/components/auth/SignupProgress.svelte';
	import { tiers } from '$lib/marketing/pricing';
	import { isPaid, parsePlan } from '$lib/onboarding/plan';
	import { emailProblem, nameProblem, normalizeEmail } from '$lib/signup/validate';
	import { t } from '$lib/i18n';

	/* Sign-up step 1: the account. Nothing is stored until the emailed link is
	   opened; the link then creates the account and continues at step 2
	   (/signup/company). */
	const next = $derived(
		page.url.searchParams.get('next') ? safeNext(page.url.searchParams.get('next')) : '/onboarding'
	);
	// The plan picked on the pricing page (`?plan=`). It travels in the sign-in
	// link, not in this browser: the control plane stores it on the new org.
	const plan = $derived(parsePlan(page.url.searchParams.get('plan')));
	const planTier = $derived(isPaid(plan) ? tiers().find((x) => x.id === plan) : undefined);

	let config = $state<AuthConfig | null>(null);
	let email = $state(page.url.searchParams.get('email') ?? '');
	let firstName = $state('');
	let lastName = $state('');
	let accept = $state(false);
	let marketing = $state(false);
	let submitted = $state(false);
	let touched: Record<string, boolean> = $state({});
	let busy = $state(false);
	let error = $state('');
	let serverField: { field: string; message: string } | null = $state(null);
	let sent: { email: string; devLink: string | null } | null = $state(null);
	let form: HTMLFormElement | undefined = $state();

	$effect(() => {
		if (!hasControlPlane()) return;
		auth
			.config()
			.then((c) => (config = c))
			.catch(() => (config = null));
	});

	const blockDisposable = $derived(config?.block_disposable_emails ?? true);
	const show = (f: string) => submitted || touched[f];

	const errors = $derived.by(() => {
		const out: Record<string, string | null> = {};
		const ep = emailProblem(email, blockDisposable);
		out.email = !show('email')
			? null
			: ep === 'required'
				? t('reg.err.emailRequired')
				: ep === 'invalid'
					? t('reg.err.emailInvalid')
					: ep === 'disposable'
						? t('reg.err.emailDisposable')
						: null;
		for (const [key, value, label] of [
			['first_name', firstName, t('reg.firstName')],
			['last_name', lastName, t('reg.lastName')]
		] as const) {
			const np = nameProblem(value);
			out[key] = !show(key)
				? null
				: np === 'required'
					? t('reg.err.nameRequired', { field: label })
					: np === 'long'
						? t('reg.err.nameLong', { max: 100 })
						: null;
		}
		out.accept_terms = submitted && !accept ? t('reg.err.consent') : null;
		if (serverField && !out[serverField.field]) out[serverField.field] = serverField.message;
		return out;
	});
	const valid = $derived(
		!emailProblem(email, blockDisposable) &&
			!nameProblem(firstName) &&
			!nameProblem(lastName) &&
			accept
	);

	function focusFirstInvalid() {
		queueMicrotask(() => form?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus());
	}

	async function submit(e?: SubmitEvent) {
		e?.preventDefault();
		submitted = true;
		error = '';
		serverField = null;
		if (!valid) {
			focusFirstInvalid();
			return;
		}
		busy = true;
		try {
			const address = normalizeEmail(email);
			const res = await auth.signup({
				email: address,
				first_name: firstName.trim(),
				last_name: lastName.trim(),
				accept_terms: accept,
				marketing_opt_in: marketing,
				next,
				...(plan ? { plan } : {})
			});
			sent = { email: address, devLink: res.dev_link ?? null };
		} catch (err) {
			if (err instanceof ApiError && err.field) {
				serverField = { field: err.field, message: err.message };
				focusFirstInvalid();
			} else error = err instanceof ApiError ? err.message : t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	async function resend() {
		if (!sent) return;
		const res = await auth.signup({
			email: sent.email,
			first_name: firstName.trim(),
			last_name: lastName.trim(),
			accept_terms: true,
			marketing_opt_in: marketing,
			next,
			...(plan ? { plan } : {})
		});
		sent = { ...sent, devLink: res.dev_link ?? null };
	}

	/* GitHub signs up too; the consent travels with the round trip. */
	let githubError = $state('');
	function github(e: MouseEvent) {
		if (accept) return;
		e.preventDefault();
		githubError = t('reg.githubNeedsConsent');
	}
	const githubNext = $derived(
		plan ? `/signup/company?plan=${plan}&next=${encodeURIComponent(next)}` : next
	);
</script>

<svelte:head>
	<title>{t('auth.signupTitle')}</title>
</svelte:head>

<AuthShell variant="signup">
	<SignupProgress current={1} />
	<div class="panel form-card">
		{#if sent}
			<CheckInbox
				email={sent.email}
				devLink={sent.devLink}
				{config}
				purpose="signup"
				onresend={resend}
				onreset={() => {
					sent = null;
					submitted = false;
				}}
			/>
		{:else}
			<h1>{t('reg.accountTitle')}</h1>
			<p class="lede">{t('reg.accountLede', { days: 14 })}</p>
			{#if planTier && planTier.id !== 'growth'}
				<p class="note plan-note" data-testid="plan-note">
					{t('auth.planHint', {
						plan: planTier.name,
						price: planTier.price,
						period: planTier.period
					})}
				</p>
			{/if}

			{#if !hasControlPlane()}
				<p class="note">
					{t('gate.notConfigured1')}<span class="mono">PUBLIC_CONTROL_URL</span>{t(
						'gate.notConfigured2'
					)}
				</p>
			{:else}
				<form bind:this={form} onsubmit={submit} novalidate>
					<FormField
						id="su-email"
						label={t('reg.email')}
						hint={t('reg.emailHint')}
						error={errors.email}
					>
						<input
							id="su-email"
							class="input"
							type="email"
							name="email"
							autocomplete="email"
							required
							bind:value={email}
							oninput={() => serverField?.field === 'email' && (serverField = null)}
							onblur={() => (touched.email = email.trim() !== '' || !!touched.email)}
							aria-invalid={!!errors.email}
							aria-describedby={describedBy('su-email', 'hint', errors.email)}
							placeholder={t('auth.emailPlaceholder')}
						/>
					</FormField>
					<div class="row-2">
						<FormField id="su-first" label={t('reg.firstName')} error={errors.first_name}>
							<input
								id="su-first"
								class="input"
								name="first_name"
								autocomplete="given-name"
								required
								maxlength="100"
								bind:value={firstName}
								onblur={() =>
									(touched.first_name = firstName.trim() !== '' || !!touched.first_name)}
								aria-invalid={!!errors.first_name}
								aria-describedby={describedBy('su-first', null, errors.first_name)}
							/>
						</FormField>
						<FormField id="su-last" label={t('reg.lastName')} error={errors.last_name}>
							<input
								id="su-last"
								class="input"
								name="last_name"
								autocomplete="family-name"
								required
								maxlength="100"
								bind:value={lastName}
								onblur={() => (touched.last_name = lastName.trim() !== '' || !!touched.last_name)}
								aria-invalid={!!errors.last_name}
								aria-describedby={describedBy('su-last', null, errors.last_name)}
							/>
						</FormField>
					</div>

					<div class="consent">
						<label class="check">
							<input
								type="checkbox"
								name="accept_terms"
								bind:checked={accept}
								onchange={() => (githubError = '')}
								required
								aria-invalid={!!errors.accept_terms}
								aria-describedby={errors.accept_terms ? 'su-terms-error' : undefined}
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
						<p class="ff-error" id="su-terms-error" aria-live="polite">
							{errors.accept_terms ?? githubError}
						</p>
						<label class="check">
							<input type="checkbox" name="marketing_opt_in" bind:checked={marketing} />
							<span>{t('reg.newsletter')}<span class="sub">{t('reg.newsletterHint')}</span></span>
						</label>
					</div>

					{#if error}<p class="error" role="alert">{error}</p>{/if}
					<button class="btn btn-primary btn-block" type="submit" disabled={busy}>
						{#if busy}<span class="spinner" aria-hidden="true"></span>{t('auth.sending')}{:else}{t(
								'reg.submitAccount'
							)}{/if}
					</button>
				</form>

				{#if config?.github}
					<div class="divider">{t('auth.or')}</div>
					<a
						class="btn btn-block gh"
						href={auth.githubUrl(githubNext, { marketing })}
						onclick={github}
						aria-describedby="su-terms-error">{t('auth.github')}</a
					>
				{/if}
			{/if}

			<p class="switch">
				{t('auth.haveAccount')}
				<a
					href={isPaid(plan)
						? `/login?next=${encodeURIComponent(`/billing?checkout=${plan}`)}`
						: `/login${next === '/onboarding' ? '' : `?next=${encodeURIComponent(next)}`}`}
					>{t('auth.signIn')}</a
				>
			</p>
		{/if}
	</div>
</AuthShell>

<style>
	.plan-note {
		margin: -8px 0 20px;
		border-left: 3px solid var(--accent);
	}
	.consent {
		display: flex;
		flex-direction: column;
		gap: 10px;
		margin: 6px 0 22px;
	}
	.ff-error {
		margin: -4px 0 0 26px;
		font-size: var(--text-xs);
		color: var(--block-text);
	}
	.ff-error:empty {
		margin: 0;
	}
	.sub {
		display: block;
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.gh {
		text-decoration: none;
	}
</style>
