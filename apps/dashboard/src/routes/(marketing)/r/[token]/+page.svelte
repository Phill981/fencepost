<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { afterNavigate, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { fmtApprox, reportDescription, reportTitle } from '$lib/api/report';
	import { viewMarkerStripped } from './view-marker';
	import ClassShareBar from '$lib/components/report/ClassShareBar.svelte';
	import ReportFamilies from '$lib/components/report/ReportFamilies.svelte';
	import type { PageData } from './$types';
	import { t } from '$lib/i18n';
	import { fmtDate, fmtInt } from '$lib/utils/format';

	let { data }: { data: PageData } = $props();

	const result = $derived(data.result);
	const title = $derived(
		result.state === 'ok' ? reportTitle(result.report) : t('report.fallbackTitle')
	);
	const description = $derived(
		result.state === 'ok' ? reportDescription(result.report) : t('report.fallbackDescription')
	);

	// Link unfurlers get OpenGraph tags from the control plane at /r/<token>,
	// which sends browsers here with a `?view=1` marker (see sim/nginx.conf and
	// apps/control services/report_render.py). Drop the marker so the address
	// bar — and anything copied from it — is the stable share URL again.
	// afterNavigate, not onMount: on a full page load (every shared link) the
	// router is not ready in onMount and replaceState throws.
	afterNavigate(() => {
		const url = viewMarkerStripped(page.url);
		if (url) replaceState(url, page.state);
	});

	function longDate(iso: string): string {
		return fmtDate(new Date(`${iso.slice(0, 10)}T00:00:00Z`), { timeZone: 'UTC' });
	}
</script>

<svelte:head>
	<title>{title}</title>
	<meta name="description" content={description} />
	<meta property="og:type" content="article" />
	<meta property="og:site_name" content="Fencepost" />
	<meta property="og:title" content={title} />
	<meta property="og:description" content={description} />
	<meta name="twitter:card" content="summary" />
	<meta name="twitter:title" content={title} />
	<meta name="twitter:description" content={description} />
	{#if result.state !== 'ok'}<meta name="robots" content="noindex" />{/if}
</svelte:head>

<main class="wrap" id="main" tabindex="-1">
	{#if result.state === 'ok'}
		{@const r = result.report}
		<header class="head">
			<p class="kicker mono">
				{t('report.kicker', { from: longDate(r.from), to: longDate(r.to) })}
				{#if result.demo}<span class="demo">{t('report.demoData')}</span>{/if}
			</p>
			<h1>
				{reportTitle(r)}
			</h1>
			<p class="sub">
				{t('report.sub', { total: fmtApprox(r.totalRequests) })}
			</p>
		</header>

		<section class="hero-stats">
			<div class="big">
				<span class="big-num mono">{r.automated.text}</span>
				<span class="big-label">{t('report.ofAllAutomated')}</span>
			</div>
			<dl class="side-stats">
				<div>
					<dt>{t('report.blocked')}</dt>
					<dd class="mono">{r.blocked.text}</dd>
				</div>
				<div>
					<dt>{t('report.impersonators')}</dt>
					<dd class="mono">{r.impersonators.text}</dd>
				</div>
				<div>
					<dt>{t('report.requests')}</dt>
					<dd class="mono">≈{fmtInt(r.totalRequests)}</dd>
				</div>
			</dl>
		</section>

		<section class="block">
			<h2>{t('report.byClass')}</h2>
			<ClassShareBar classes={r.classes} />
		</section>

		<section class="block">
			<h2>{t('report.topFamilies')}</h2>
			<p class="note">{t('report.shareOfAutomated')}</p>
			<ReportFamilies families={r.families} />
		</section>

		<p class="fineprint">
			{t('report.fineprint', { date: longDate(r.generatedAt) })}
		</p>
	{:else}
		<section class="state">
			{#if result.state === 'notfound'}
				<h1>{t('report.notFound')}</h1>
				<p class="sub">{t('report.notFoundBody')}</p>
			{:else}
				<h1>{t('report.unavailable')}</h1>
				<p class="sub">{t('report.unavailableBody')}</p>
			{/if}
		</section>
	{/if}

	<aside class="cta panel">
		<div>
			<h2>{t('report.ctaTitle')}</h2>
			<p>{t('report.ctaBody')}</p>
		</div>
		<a class="btn btn-primary cta-btn" href={localHref('/')}>{t('report.cta')}</a>
	</aside>
</main>

<style>
	.wrap {
		max-width: 760px;
		margin: 0 auto;
		padding-left: 24px;
		padding-right: 24px;
		padding-bottom: 96px;
	}
	.head {
		padding: 64px 0 24px;
	}
	.kicker {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin: 0 0 10px;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 8px;
	}
	.demo {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 7px;
		font-size: 11px;
		font-weight: 600;
		font-family: var(--font-ui);
		color: var(--ink-2);
		background: var(--ink-soft);
		border-radius: var(--radius-pill);
		vertical-align: middle;
	}
	h1 {
		font-size: var(--text-3xl);
		font-weight: 600;
		letter-spacing: -0.025em;
		line-height: 1.1;
		margin: 0 0 14px;
		overflow-wrap: anywhere;
	}
	.site {
		font-weight: 600;
	}
	.sub {
		font-size: var(--text-md);
		color: var(--ink-2);
		max-width: 60ch;
		margin: 0;
	}
	.hero-stats {
		display: grid;
		grid-template-columns: minmax(0, 1.4fr) minmax(0, 1fr);
		gap: 24px;
		align-items: end;
		padding: 24px 0;
		border-top: 1px solid var(--border);
		border-bottom: 1px solid var(--border);
	}
	.big {
		display: flex;
		flex-direction: column;
		gap: 4px;
	}
	.big-num {
		/* the one oversized figure on the page; scales with the viewport */
		font-size: clamp(48px, 12vw, 88px);
		font-weight: 600;
		line-height: 1;
		letter-spacing: -0.03em;
		color: var(--ink);
	}
	.big-label {
		font-size: var(--text-md);
		color: var(--ink-2);
	}
	.side-stats {
		display: grid;
		gap: 10px;
		margin: 0;
	}
	.side-stats div {
		display: flex;
		justify-content: space-between;
		gap: 12px;
		border-bottom: 1px dotted var(--rule);
		padding-bottom: 6px;
	}
	.side-stats dt {
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.side-stats dd {
		margin: 0;
		font-size: var(--text-md);
		font-weight: 600;
	}
	.block {
		padding: 28px 0 4px;
	}
	.block h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 12px;
	}
	.note {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin: -6px 0 8px;
	}
	.fineprint {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin: 24px 0 0;
		max-width: 70ch;
	}
	.state {
		padding: 72px 0 32px;
	}
	.cta {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		margin-top: 48px;
		padding: 28px 32px;
		border-radius: var(--radius-xl);
	}
	.cta h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 4px;
	}
	.cta p {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
		max-width: 46ch;
	}
	.cta-btn {
		text-decoration: none;
		height: 36px;
		padding: 0 16px;
	}
	@media (max-width: 620px) {
		.hero-stats {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
