<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { hostHref } from '$lib/hosts';
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { sendInquiry } from '$lib/api/public';
	import { isPlaceholder } from '$lib/legal/company';
	import { liveCompany, loadLiveCompany } from '$lib/legal/companyLive.svelte';
	import { t } from '$lib/i18n';

	const PITCH = ['protect', 'clean', 'report'] as const;
	const FEATURES = ['portfolio', 'whitelabel', 'analytics', 'public', 'alerts', 'eu'] as const;
	const FEATURE_HREF: Record<(typeof FEATURES)[number], string> = {
		portfolio: '/portfolio',
		whitelabel: '/settings',
		analytics: '/resources/bot-free-analytics',
		public: '/docs/privacy#public-report',
		alerts: '/alerts',
		eu: '/gdpr'
	};
	const STEPS = [1, 2, 3] as const;

	// No invented contact: a mailto only once company.ts holds a real address.
	loadLiveCompany();
	const contact = $derived(isPlaceholder(liveCompany.value.email) ? null : liveCompany.value.email);

	let email = $state('');
	let company = $state('');
	let sites = $state<number | null>(null);
	let message = $state('');
	let website = $state('');
	let phase = $state<'idle' | 'sending' | 'sent' | 'error'>('idle');
	let reason = $state('');

	async function submit(e: SubmitEvent) {
		e.preventDefault();
		if (phase === 'sending') return;
		phase = 'sending';
		const out = await sendInquiry({
			email: email.trim(),
			company: company.trim(),
			sites: typeof sites === 'number' && Number.isFinite(sites) ? sites : null,
			message: message.trim(),
			website
		});
		if (out.ok) {
			phase = 'sent';
			return;
		}
		phase = 'error';
		reason =
			out.code === 'rate'
				? t('radar.err.rate')
				: out.code === 'unavailable'
					? t('radar.err.unavailable')
					: (out.reason ?? t('radar.err.generic'));
	}
</script>

<SeoHead title={t('ag.title')} description={t('ag.description')} path="/agencies" />

<main id="main" tabindex="-1">
	<section class="hero glow-bg">
		<div class="wrap">
			<p class="eyebrow">{t('ag.eyebrow')}</p>
			<h1>{t('ag.h1')}</h1>
			<p class="sub">{t('ag.sub')}</p>
			<div class="ctas">
				<a class="btn btn-primary btn-lg" href="#waitlist">{t('ag.ctaPrimary')}</a>
				<a class="btn btn-lg" href={localHref('/portfolio')}>{t('ag.ctaSecondary')} &rarr;</a>
			</div>
		</div>
	</section>

	<section class="wrap section" aria-labelledby="pitch-h">
		<h2 id="pitch-h">{t('ag.pitchTitle')}</h2>
		<p class="lead">{t('ag.pitchLead')}</p>
		<ol class="pitch">
			{#each PITCH as id, i (id)}
				<li class="panel">
					<span class="step-n" aria-hidden="true">{i + 1}</span>
					<h3>{t(`ag.pitch.${id}.title`)}</h3>
					<p>{t(`ag.pitch.${id}.body`)}</p>
				</li>
			{/each}
		</ol>
	</section>

	<section class="band" aria-labelledby="feat-h">
		<div class="wrap">
			<h2 id="feat-h">{t('ag.featuresTitle')}</h2>
			<div class="features">
				{#each FEATURES as id (id)}
					<article class="feature">
						<h3><a href={hostHref(localHref(FEATURE_HREF[id]))}>{t(`ag.feat.${id}.title`)}</a></h3>
						<p>{t(`ag.feat.${id}.body`)}</p>
					</article>
				{/each}
			</div>
		</div>
	</section>

	<section class="wrap section" aria-labelledby="how-h">
		<h2 id="how-h">{t('ag.howTitle')}</h2>
		<div class="how">
			{#each STEPS as n (n)}
				<div class="how-step">
					<span class="step-n" aria-hidden="true">{n}</span>
					<h3>{t(`ag.how${n}.title`)}</h3>
					<p>{t(`ag.how${n}.body`)}</p>
				</div>
			{/each}
		</div>
		<div class="honest panel-inset">
			<h3>{t('ag.honestTitle')}</h3>
			<ul>
				<li>{t('ag.honest1')}</li>
				<li>{t('ag.honest2')}</li>
				<li>{t('ag.honest3')}</li>
			</ul>
		</div>
	</section>

	<section id="waitlist" class="wrap section form-section" aria-labelledby="form-h">
		<div class="form-copy">
			<h2 id="form-h">{t('ag.formTitle')}</h2>
			<p class="lead">{t('ag.formLead')}</p>
			<p class="muted small">
				{t('ag.privacy')} <a href={localHref('/legal/privacy')}>{t('site.privacy')}</a>
			</p>
		</div>
		<div class="panel form-card">
			{#if phase === 'sent'}
				<p class="done" role="status">{t('ag.sent')}</p>
			{:else}
				<form onsubmit={submit}>
					<div class="field">
						<label for="ag-email">{t('ag.email')}</label>
						<input
							id="ag-email"
							class="input"
							type="email"
							autocomplete="email"
							required
							maxlength="254"
							bind:value={email}
						/>
					</div>
					<div class="row">
						<div class="field">
							<label for="ag-company"
								>{t('ag.company')} <span class="muted">({t('ag.optional')})</span></label
							>
							<input
								id="ag-company"
								class="input"
								type="text"
								autocomplete="organization"
								maxlength="200"
								bind:value={company}
							/>
						</div>
						<div class="field">
							<label for="ag-sites"
								>{t('ag.sites')} <span class="muted">({t('ag.optional')})</span></label
							>
							<input
								id="ag-sites"
								class="input"
								type="number"
								min="0"
								max="100000"
								inputmode="numeric"
								bind:value={sites}
							/>
						</div>
					</div>
					<div class="field">
						<label for="ag-message"
							>{t('ag.message')} <span class="muted">({t('ag.optional')})</span></label
						>
						<textarea id="ag-message" class="input" rows="4" maxlength="2000" bind:value={message}
						></textarea>
					</div>
					<div class="hp" aria-hidden="true">
						<label for="ag-website">{t('ag.honeypot')}</label>
						<input
							id="ag-website"
							type="text"
							tabindex="-1"
							autocomplete="off"
							bind:value={website}
						/>
					</div>
					<div class="actions">
						<button class="btn btn-primary" type="submit" disabled={phase === 'sending'}
							>{phase === 'sending' ? t('ag.sending') : t('ag.send')}</button
						>
						{#if contact}
							<a href="mailto:{contact}">{t('ag.mailto')}</a>
						{/if}
					</div>
					{#if phase === 'error'}
						<p class="error" role="alert">
							{t('ag.error', { reason })}
							{#if !contact}{t('ag.mailtoMissing')}{/if}
						</p>
					{/if}
				</form>
			{/if}
		</div>
	</section>
</main>

<style>
	.wrap {
		max-width: 1120px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
	}
	.hero {
		padding: 96px 0 72px;
	}
	h1 {
		font-size: var(--text-display);
		font-weight: 600;
		letter-spacing: -0.03em;
		line-height: 1.04;
		margin: 18px 0 20px;
	}
	.sub {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 58ch;
		margin: 0 0 30px;
	}
	.ctas {
		display: flex;
		gap: 12px;
		flex-wrap: wrap;
	}
	.section {
		padding-top: 96px;
		padding-bottom: 96px;
		scroll-margin-top: 72px;
	}
	h2 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 0 0 14px;
		max-width: 26ch;
	}
	h3 {
		font-size: var(--text-lg);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0 0 8px;
	}
	.lead {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 62ch;
		margin: 0 0 40px;
	}
	.pitch {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 20px;
	}
	.pitch li {
		padding: 26px;
	}
	.pitch p,
	.feature p,
	.how-step p {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.step-n {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 30px;
		height: 30px;
		margin-bottom: 14px;
		font-size: var(--text-sm);
		font-weight: 600;
		color: var(--accent-text);
		background: var(--accent-tint);
		border-radius: var(--radius-pill);
	}
	.band {
		border-top: 1px solid var(--border);
		border-bottom: 1px solid var(--border);
		background: var(--surface-2);
		padding: 88px 0;
	}
	.band h2 {
		margin-bottom: 36px;
	}
	.features {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 32px 28px;
	}
	.feature {
		padding-top: 14px;
		border-top: 1px solid var(--border-strong);
	}
	.feature h3 {
		font-size: var(--text-md);
	}
	.feature h3 a {
		color: var(--ink);
		text-decoration: none;
	}
	.feature h3 a:hover {
		color: var(--accent);
		text-decoration: underline;
	}
	.how {
		display: grid;
		grid-template-columns: repeat(3, minmax(0, 1fr));
		gap: 28px;
		margin: 32px 0 40px;
	}
	.how-step {
		border-left: 2px solid var(--accent-ring);
		padding-left: 18px;
	}
	.honest {
		padding: 20px 24px;
	}
	.honest h3 {
		font-size: var(--text-md);
	}
	.honest ul {
		margin: 0;
		padding-left: 18px;
		font-size: var(--text-sm);
		line-height: 1.7;
		color: var(--ink-2);
	}
	.form-section {
		display: grid;
		grid-template-columns: minmax(0, 5fr) minmax(0, 6fr);
		gap: 48px;
		align-items: start;
	}
	.small {
		font-size: var(--text-sm);
	}
	.form-card {
		padding: 28px;
	}
	form {
		display: flex;
		flex-direction: column;
		gap: 16px;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 6px;
		min-width: 0;
	}
	.field label {
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.row {
		display: grid;
		grid-template-columns: minmax(0, 2fr) minmax(0, 1fr);
		gap: 14px;
	}
	textarea.input {
		height: auto;
		padding-top: 8px;
		padding-bottom: 8px;
		resize: vertical;
		font: inherit;
		font-size: var(--text-sm);
	}
	/* Off-screen, not display:none, so form-filling bots still see it. */
	.hp {
		position: absolute;
		left: -10000px;
		width: 1px;
		height: 1px;
		overflow: hidden;
	}
	.actions {
		display: flex;
		align-items: center;
		gap: 18px;
		font-size: var(--text-sm);
	}
	.done {
		margin: 0;
		font-size: var(--text-md);
		line-height: 1.6;
	}
	.error {
		margin: 0;
		padding: 10px 14px;
		border-left: 3px solid var(--block);
		background: var(--block-tint);
		border-radius: var(--radius);
		font-size: var(--text-sm);
	}
</style>
