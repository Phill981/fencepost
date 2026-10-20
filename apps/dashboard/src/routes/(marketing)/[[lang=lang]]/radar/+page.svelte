<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { onMount, tick } from 'svelte';
	import { replaceState } from '$app/navigation';
	import { scrollRegion } from '$lib/a11y/scrollRegion';
	import SeoHead from '$lib/marketing/SeoHead.svelte';
	import { FAMILIES, PURPOSE_INFO, verifySummary } from '$lib/marketing/bots-data';
	import {
		domainFromQuery,
		fetchRadar,
		highlights,
		type RadarEntry,
		type RadarErrorCode,
		type RadarResult,
		type RadarStatus
	} from '$lib/api/public';
	import { t } from '$lib/i18n';
	import { fmtDateTime } from '$lib/utils/format';

	type Filter = 'all' | RadarStatus | 'unmentioned';
	const FILTERS: Filter[] = ['all', 'blocked', 'partial', 'allowed', 'unmentioned'];
	const BADGE: Record<RadarStatus, string> = {
		allowed: 'badge-allow',
		partial: 'badge-warn',
		blocked: 'badge-block'
	};

	let domain = $state('');
	let busy = $state(false);
	let error = $state<RadarErrorCode | null>(null);
	let result = $state<RadarResult | null>(null);
	let filter = $state<Filter>('all');
	let copied = $state(false);
	let resultEl = $state<HTMLElement | null>(null);

	const rows = $derived.by(() => {
		if (!result) return [];
		const list = result.families;
		if (filter === 'all') return list;
		if (filter === 'unmentioned') return list.filter((f) => !f.mentioned);
		return list.filter((f) => f.mentioned && f.status === filter);
	});
	const robotsRead = $derived(result?.robots.status === 'ok');
	const robotsMissing = $derived(result?.robots.status === 'missing');
	const tops = $derived(result ? highlights(result) : []);

	const filterLabel = (f: Filter) =>
		f === 'all'
			? t('radar.filterAll')
			: f === 'unmentioned'
				? t('radar.notMentioned')
				: t(`radar.status.${f}`);

	const filterCount = (f: Filter) => {
		if (!result) return 0;
		if (f === 'all') return result.families.length;
		if (f === 'unmentioned') return result.summary.not_mentioned;
		return result.summary[f];
	};

	const purposeLabel = (e: RadarEntry) => (e.purpose ? PURPOSE_INFO[e.purpose].label : '');
	const verifyLabel = (e: RadarEntry) => verifySummary(e.verify.length ? e.verify : ['none']);

	async function scan(value: string) {
		const d = value.trim();
		if (!d || busy) return;
		busy = true;
		error = null;
		const out = await fetchRadar(d);
		busy = false;
		if (!out.ok) {
			error = out.code;
			result = null;
			return;
		}
		result = out.value;
		filter = 'all';
		domain = out.value.domain;
		replaceState(`/radar?d=${encodeURIComponent(out.value.domain)}`, {});
		await tick();
		resultEl?.focus();
	}

	function submit(e: SubmitEvent) {
		e.preventDefault();
		void scan(domain);
	}

	async function share() {
		if (!result) return;
		const url = `${location.origin}/radar?d=${encodeURIComponent(result.domain)}`;
		try {
			await navigator.clipboard.writeText(url);
			copied = true;
			setTimeout(() => (copied = false), 2000);
		} catch {
			copied = false;
		}
	}

	// A shared result URL (/radar?d=example.com) scans on arrival. Read in the
	// browser only: the page is prerendered without a query string.
	onMount(() => {
		const d = domainFromQuery(location.search);
		if (d) {
			domain = d;
			void scan(d);
		}
	});
</script>

<SeoHead
	title={t('radar.title')}
	description={t('radar.description', { n: FAMILIES.length })}
	path="/radar"
/>

<main id="main" tabindex="-1">
	<section class="hero glow-bg">
		<div class="wrap">
			<p class="eyebrow">{t('radar.eyebrow')}</p>
			<h1>{t('radar.h1')}</h1>
			<p class="sub">{t('radar.sub', { n: FAMILIES.length })}</p>
			<form
				class="scan panel"
				method="get"
				action="/radar"
				onsubmit={submit}
				role="search"
				aria-label={t('radar.h1')}
			>
				<label class="sr-only" for="radar-domain">{t('radar.label')}</label>
				<input
					id="radar-domain"
					name="d"
					class="input"
					type="text"
					inputmode="url"
					autocomplete="url"
					spellcheck="false"
					maxlength="253"
					placeholder={t('radar.placeholder')}
					bind:value={domain}
					aria-describedby="radar-privacy"
					required
				/>
				<button class="btn btn-primary btn-lg" type="submit" disabled={busy}>
					{busy ? t('radar.scanning') : t('radar.submit')}
				</button>
			</form>
			<p class="muted privacy" id="radar-privacy">{t('radar.privacy')}</p>
			<p class="status" role="status" aria-live="polite">
				{#if busy}{t('radar.scanning')}{/if}
			</p>
			{#if error}
				<p class="error" role="alert">{t(`radar.err.${error}`)}</p>
			{/if}
		</div>
	</section>

	{#if result}
		<section class="wrap result" bind:this={resultEl} tabindex="-1" aria-labelledby="verdict-h">
			<div class="panel verdict">
				<div class="verdict-head">
					<h2 id="verdict-h">{t('radar.verdictTitle', { domain: result.domain })}</h2>
					<button class="btn btn-sm" type="button" onclick={share}>
						{copied ? t('radar.shareCopied') : t('radar.share')}
					</button>
				</div>

				{#if robotsMissing}
					<p class="callout">{t('radar.robotsMissing')}</p>
				{:else if !robotsRead}
					<p class="callout warn">
						{t('radar.robotsBad', {
							reason: t(
								`radar.reason.${result.robots.status as 'not_text' | 'too_large' | 'unreachable' | 'error'}`
							)
						})}
					</p>
				{/if}

				<ul class="tally">
					<li>
						<span class="badge badge-allow"
							>{t('radar.verdictAllowed', { count: result.summary.allowed })}</span
						>
					</li>
					<li>
						<span class="badge badge-block"
							>{t('radar.verdictBlocked', { count: result.summary.blocked })}</span
						>
					</li>
					{#if result.summary.partial}
						<li>
							<span class="badge badge-warn"
								>{t('radar.verdictPartial', { count: result.summary.partial })}</span
							>
						</li>
					{/if}
					<li>
						<span class="badge badge-ink"
							>{t('radar.verdictUnmentioned', { count: result.summary.not_mentioned })}</span
						>
					</li>
					<li>
						<span class="badge {result.llms.status === 'ok' ? 'badge-allow' : 'badge-ink'}"
							>{result.llms.status === 'ok' ? t('radar.llmsPresent') : t('radar.llmsMissing')}</span
						>
					</li>
				</ul>

				{#if tops.length}
					<p class="tops">
						{#each tops as f, i (f.id)}{i > 0 ? ' · ' : ''}<a
								href={localHref(`/bots/${f.slug}`)}
								class="mono">{f.name}</a
							>
							{t(`radar.status.${f.status}`)}{/each}
					</p>
				{/if}
				{#if robotsRead}
					<p class="line">
						{t('radar.wildcard', { status: t(`radar.status.${result.summary.wildcard}`) })}
					</p>
				{/if}
				{#if result.summary.search_blocked}
					<p class="callout warn">
						{t('radar.searchWarn', { count: result.summary.search_blocked })}
					</p>
				{/if}

				<dl class="files">
					<dt>{t('radar.files')}</dt>
					<dd>
						<span class="mono">/robots.txt</span>
						{t(`radar.file.${result.robots.status}`)} ·
						<span class="mono">/llms.txt</span>
						{t(`radar.file.${result.llms.status}`)}
					</dd>
				</dl>
				<p class="muted meta">
					{t('radar.checked', {
						time: fmtDateTime(result.checked_at),
						v: result.catalog_version
					})}{#if result.cached}
						· {t('radar.cached')}{/if}
				</p>
			</div>

			<div class="table-head">
				<h2>{t('radar.tableTitle')}</h2>
				<div class="seg" role="group" aria-label={t('radar.filterLabel')}>
					{#each FILTERS as f (f)}
						<button
							type="button"
							class="seg-btn"
							aria-pressed={filter === f}
							onclick={() => (filter = f)}>{filterLabel(f)} ({filterCount(f)})</button
						>
					{/each}
				</div>
			</div>
			<div
				class="table-scroll panel"
				role="region"
				aria-label={t('radar.tableTitle')}
				use:scrollRegion
			>
				<table class="data">
					<thead>
						<tr>
							<th scope="col">{t('radar.col.crawler')}</th>
							<th scope="col">{t('radar.col.purpose')}</th>
							<th scope="col">{t('radar.col.robots')}</th>
							<th scope="col">{t('radar.col.named')}</th>
							<th scope="col">{t('radar.col.verify')}</th>
						</tr>
					</thead>
					<tbody>
						{#each rows as f (f.id)}
							<tr>
								<th scope="row">
									<a class="mono" href={localHref(`/bots/${f.slug}`)}>{f.name}</a>
									<span class="muted op">{f.operator}</span>
								</th>
								<td>{purposeLabel(f)}</td>
								<td><span class="badge {BADGE[f.status]}">{t(`radar.status.${f.status}`)}</span></td
								>
								<td>{f.mentioned ? t('radar.named') : t('radar.inherited')}</td>
								<td class="verify">{verifyLabel(f)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		</section>
	{/if}

	<section class="wrap limits" aria-label={t('radar.knowTitle')}>
		<div class="panel know">
			<h2>{t('radar.knowTitle')}</h2>
			<ul>
				<li>{t('radar.know1')}</li>
				<li>{t('radar.know2')}</li>
				<li>{t('radar.know3')}</li>
			</ul>
		</div>
		<div class="panel cannot">
			<h2>{t('radar.cannotTitle')}</h2>
			<ul>
				<li>{t('radar.cannot1')}</li>
				<li>{t('radar.cannot2')}</li>
				<li>{t('radar.cannot3')}</li>
			</ul>
		</div>
	</section>

	<section class="cta-band">
		<div class="wrap cta-inner">
			<h2>{t('radar.ctaTitle')}</h2>
			<p>{t('radar.ctaBody')}</p>
			<div class="ctas">
				<a class="btn btn-primary btn-lg" href={localHref('/docs/getting-started')}
					>{t('radar.ctaInstall')} &rarr;</a
				>
				<a class="btn btn-lg" href={localHref('/crawlers')}>{t('radar.ctaDirectory')}</a>
			</div>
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
		padding: 88px 0 40px;
	}
	h1 {
		font-size: var(--text-display);
		font-weight: 600;
		letter-spacing: -0.03em;
		line-height: 1.04;
		margin: 18px 0 18px;
	}
	.sub {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 60ch;
		margin: 0 0 32px;
	}
	.scan {
		display: flex;
		gap: 10px;
		padding: 10px;
		max-width: 640px;
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-md);
	}
	.scan .input {
		flex: 1;
		height: 42px;
		font-size: var(--text-md);
	}
	.privacy {
		font-size: var(--text-xs);
		max-width: 640px;
		margin: 12px 0 0;
		line-height: 1.5;
	}
	.status {
		min-height: 1em;
		margin: 8px 0 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.error {
		margin: 8px 0 0;
		max-width: 640px;
		padding: 10px 14px;
		border-left: 3px solid var(--block);
		background: var(--block-tint);
		border-radius: var(--radius);
		font-size: var(--text-sm);
		color: var(--ink);
	}
	h2 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.015em;
		margin: 0;
	}
	.result {
		padding-top: 24px;
		padding-bottom: 24px;
		outline: none;
		scroll-margin-top: 80px;
	}
	.verdict {
		padding: 26px 28px;
		animation: fade-up var(--dur) var(--ease) both;
	}
	.verdict-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		margin-bottom: 18px;
	}
	.tally {
		list-style: none;
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin: 0 0 16px;
		padding: 0;
	}
	.tally .badge {
		font-size: var(--text-sm);
		height: 28px;
		padding: 0 12px;
	}
	.tops,
	.line {
		margin: 0 0 10px;
		font-size: var(--text-md);
		line-height: 1.6;
	}
	.callout {
		margin: 0 0 16px;
		padding: 10px 14px;
		border-left: 3px solid var(--accent);
		background: var(--accent-tint);
		border-radius: var(--radius);
		font-size: var(--text-sm);
		line-height: 1.55;
	}
	.callout.warn {
		border-left-color: var(--warn);
		background: var(--warn-tint);
	}
	.files {
		display: flex;
		gap: 12px;
		margin: 14px 0 4px;
		font-size: var(--text-sm);
	}
	.files dt {
		color: var(--ink-2);
		font-weight: 500;
	}
	.files dd {
		margin: 0;
	}
	.meta {
		margin: 0;
		font-size: var(--text-xs);
	}
	.table-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 16px;
		flex-wrap: wrap;
		margin: 40px 0 14px;
	}
	.table-scroll {
		overflow: auto;
		max-height: 70vh;
		padding: 0;
	}
	table th[scope='row'] {
		text-align: left;
		font-weight: 500;
	}
	.op {
		margin-left: 8px;
		font-size: var(--text-xs);
	}
	.verify {
		color: var(--ink-2);
	}
	.limits {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 20px;
		padding-top: 48px;
		padding-bottom: 96px;
	}
	.limits .panel {
		padding: 24px 26px;
	}
	.limits h2 {
		font-size: var(--text-lg);
		margin-bottom: 12px;
	}
	.limits ul {
		margin: 0;
		padding-left: 18px;
		display: flex;
		flex-direction: column;
		gap: 8px;
		font-size: var(--text-sm);
		line-height: 1.6;
		color: var(--ink-2);
	}
	.know {
		border-top: 3px solid var(--accent);
	}
	.cannot {
		border-top: 3px solid var(--warn);
	}
	.cta-band {
		position: relative;
		padding: 104px 0;
		border-top: 1px solid var(--border);
		overflow: hidden;
	}
	.cta-band::before {
		content: '';
		position: absolute;
		inset: 0;
		pointer-events: none;
		background: radial-gradient(50% 70% at 50% 100%, var(--glow-accent), transparent 70%);
	}
	.cta-inner {
		position: relative;
		text-align: center;
	}
	.cta-inner h2 {
		font-size: var(--text-3xl);
		letter-spacing: -0.025em;
		margin-bottom: 14px;
	}
	.cta-inner p {
		font-size: var(--text-lg);
		line-height: 1.55;
		color: var(--ink-2);
		max-width: 56ch;
		margin: 0 auto 28px;
	}
	.ctas {
		display: flex;
		gap: 12px;
		justify-content: center;
	}
</style>
