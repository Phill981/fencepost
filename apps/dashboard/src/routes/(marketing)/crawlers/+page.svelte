<script lang="ts">
	import {
		BOTS_VERSION,
		FAMILIES,
		PURPOSE_INFO,
		RAW_TOOLS,
		SEARCH_ENGINES,
		familiesByOperator,
		verifySummary,
		type BotFamily,
		type Purpose
	} from '$lib/marketing/bots-data';
	import { t } from '$lib/i18n';

	let query = $state('');

	const matches = (f: BotFamily, q: string) =>
		f.name.toLowerCase().includes(q) ||
		f.operator.toLowerCase().includes(q) ||
		f.purpose.includes(q) ||
		PURPOSE_INFO[f.purpose].label.toLowerCase().includes(q) ||
		f.ua_tokens.some((tok) => tok.toLowerCase().includes(q));

	const filtered = $derived.by(() => {
		const q = query.trim().toLowerCase();
		return q ? FAMILIES.filter((f) => matches(f, q)) : FAMILIES;
	});
	const grouped = $derived(familiesByOperator(filtered));

	const PURPOSES: Purpose[] = ['training', 'search', 'agent'];
</script>

<svelte:head>
	<title>{t('crawl.title')}</title>
	<meta name="description" content={t('crawl.description')} />
</svelte:head>

<main class="wrap" id="main" tabindex="-1">
	<header class="head">
		<h1>{t('crawl.h1')}</h1>
		<p class="sub">
			{t('crawl.sub', {
				families: FAMILIES.length,
				search: SEARCH_ENGINES.length,
				raw: RAW_TOOLS.length
			})}
		</p>
		<p class="mono version">{t('crawl.version', { v: BOTS_VERSION })}</p>
	</header>

	<section class="legend" aria-label={t('crawl.legend')}>
		{#each PURPOSES as p (p)}
			<div class="panel legend-item">
				<span class="badge">{PURPOSE_INFO[p].label}</span>
				<p>{PURPOSE_INFO[p].explain}</p>
			</div>
		{/each}
	</section>

	<div class="search-row">
		<input
			class="input"
			type="search"
			placeholder={t('crawl.placeholder')}
			aria-label={t('crawl.filter')}
			aria-describedby="crawl-count"
			bind:value={query}
		/>
		<span class="muted" id="crawl-count" role="status"
			>{t('crawl.count', { n: filtered.length, total: FAMILIES.length })}</span
		>
	</div>

	{#if grouped.length === 0}
		<p class="muted empty">{t('crawl.noMatch', { q: query })}</p>
	{/if}

	{#each grouped as [operator, families] (operator)}
		<section class="operator">
			<h2>{operator}</h2>
			<div class="family-list">
				{#each families as f (f.id)}
					<article class="panel family">
						<div class="family-head">
							<h3 class="mono">{f.name}</h3>
							<span class="badge">{PURPOSE_INFO[f.purpose].label}</span>
						</div>
						<dl>
							<dt>{t('crawl.uaToken')}</dt>
							<dd class="mono">{f.ua_tokens.join(', ')}</dd>
							<dt>{t('crawl.verifiedBy')}</dt>
							<dd>{verifySummary(f.verify)}</dd>
						</dl>
						<p class="explain">{PURPOSE_INFO[f.purpose].explain}</p>
						{#if f.doc_url}
							<a class="doc" href={f.doc_url} rel="noopener noreferrer" target="_blank"
								>{t('crawl.docs')}<span class="sr-only">: {f.name} {t('auth.opensNewTab')}</span>
								<span aria-hidden="true">&rarr;</span></a
							>
						{/if}
					</article>
				{/each}
			</div>
		</section>
	{/each}

	<section class="extra">
		<h2>{t('crawl.searchTitle')}</h2>
		<p class="extra-sub muted">{t('crawl.searchSub')}</p>
		<ul class="chip-list">
			{#each SEARCH_ENGINES as se (se.id)}
				<li>
					<span class="mono">{se.name}</span>
					<span class="muted">({se.operator}, {verifySummary(se.verify)})</span>
				</li>
			{/each}
		</ul>
	</section>

	<section class="extra">
		<h2>{t('crawl.rawTitle')}</h2>
		<p class="extra-sub muted">{t('crawl.rawSub')}</p>
		<ul class="chip-list">
			{#each RAW_TOOLS as tool (tool.id)}
				<li><span class="mono">{tool.name}</span></li>
			{/each}
		</ul>
	</section>
</main>

<style>
	.wrap {
		max-width: 1040px;
		margin: 0 auto;
		padding-left: var(--gutter);
		padding-right: var(--gutter);
	}

	.head {
		padding: 48px 0 24px;
	}
	h1 {
		font-size: var(--text-xl);
		font-weight: 600;
		letter-spacing: -0.01em;
		margin: 0 0 10px;
	}
	.sub {
		font-size: var(--text-md);
		color: var(--ink-2);
		max-width: 64ch;
		margin: 0 0 10px;
	}
	.version {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin: 0;
	}

	/* ------------------------------ Legend ------------------------------ */
	.legend {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
		gap: 12px;
		margin-bottom: 28px;
	}
	.legend-item {
		padding: 14px;
	}
	.legend-item p {
		margin: 8px 0 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}

	/* ------------------------------ Search ------------------------------ */
	.search-row {
		display: flex;
		align-items: center;
		gap: 12px;
		flex-wrap: wrap;
		margin-bottom: 8px;
	}
	.search-row .input {
		flex: 1;
		min-width: 240px;
		max-width: 420px;
	}
	.empty {
		padding: 24px 0;
	}

	/* ---------------------------- Directory ---------------------------- */
	.operator {
		padding: 24px 0 8px;
	}
	.operator h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 12px;
	}
	.family-list {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
		gap: 12px;
	}
	@media (max-width: 400px) {
		.family-list {
			grid-template-columns: 1fr;
		}
	}
	.family {
		padding: 14px;
		transition: border-color 0.15s ease;
	}
	.family:hover {
		border-color: var(--accent);
	}
	.family-head {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 8px;
		margin-bottom: 8px;
	}
	.family h3 {
		font-size: var(--text-md);
		font-weight: 600;
		margin: 0;
	}
	dl {
		display: grid;
		grid-template-columns: auto 1fr;
		gap: 2px 12px;
		margin: 0 0 8px;
		font-size: var(--text-xs);
	}
	dt {
		color: var(--ink-2);
	}
	dd {
		margin: 0;
		overflow-wrap: anywhere;
	}
	.explain {
		font-size: var(--text-xs);
		color: var(--ink-2);
		margin: 0 0 8px;
	}
	.doc {
		font-size: var(--text-xs);
	}

	/* --------------------------- Extra sections --------------------------- */
	.extra {
		border-top: 1px solid var(--border);
		margin-top: 32px;
		padding-top: 24px;
	}
	.extra h2 {
		font-size: var(--text-lg);
		font-weight: 600;
		margin: 0 0 8px;
	}
	.extra-sub {
		font-size: var(--text-sm);
		max-width: 64ch;
		margin: 0 0 12px;
	}
	.chip-list {
		list-style: none;
		display: flex;
		flex-wrap: wrap;
		gap: 8px 20px;
		margin: 0;
		padding: 0;
		font-size: var(--text-sm);
	}
	.chip-list .muted {
		font-size: var(--text-xs);
	}
</style>
