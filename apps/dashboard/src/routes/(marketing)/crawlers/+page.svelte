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

	let query = $state('');

	const matches = (f: BotFamily, q: string) =>
		f.name.toLowerCase().includes(q) ||
		f.operator.toLowerCase().includes(q) ||
		f.purpose.includes(q) ||
		f.ua_tokens.some((t) => t.toLowerCase().includes(q));

	const filtered = $derived.by(() => {
		const q = query.trim().toLowerCase();
		return q ? FAMILIES.filter((f) => matches(f, q)) : FAMILIES;
	});
	const grouped = $derived(familiesByOperator(filtered));

	const PURPOSES: Purpose[] = ['training', 'search', 'agent'];
</script>

<svelte:head>
	<title>The operator table — Fencepost</title>
	<meta
		name="description"
		content="Every AI crawler family Fencepost identifies: operator, user-agent token, purpose, and how its identity is verified. Versioned, refreshed daily, open source."
	/>
</svelte:head>

<main class="wrap">
	<header class="head">
		<h1>The operator table</h1>
		<p class="sub">
			Every request to your site is classified against this table — {FAMILIES.length} AI crawler families,
			{SEARCH_ENGINES.length} verified search engines and {RAW_TOOLS.length} raw tools. It is versioned,
			refreshed daily, and open source.
		</p>
		<p class="mono version">table version {BOTS_VERSION}</p>
	</header>

	<section class="legend" aria-label="What each purpose means">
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
			placeholder="Filter by name, operator, UA token or purpose…"
			aria-label="Filter crawler families"
			bind:value={query}
		/>
		<span class="muted">{filtered.length} of {FAMILIES.length} families</span>
	</div>

	{#if grouped.length === 0}
		<p class="muted empty">No family matches “{query}”.</p>
	{/if}

	{#each grouped as [operator, families] (operator)}
		<section class="operator">
			<h2>{operator}</h2>
			<div class="family-list">
				{#each families as f (f.id)}
					<article class="panel family">
						<div class="family-head">
							<h3 class="mono">{f.name}</h3>
							<span class="badge">{f.purpose}</span>
						</div>
						<dl>
							<dt>UA token</dt>
							<dd class="mono">{f.ua_tokens.join(', ')}</dd>
							<dt>Verified by</dt>
							<dd>{verifySummary(f.verify)}</dd>
						</dl>
						<p class="explain">{PURPOSE_INFO[f.purpose].explain}</p>
						{#if f.doc_url}
							<a class="doc" href={f.doc_url} rel="noopener noreferrer" target="_blank"
								>Operator documentation &rarr;</a
							>
						{/if}
					</article>
				{/each}
			</div>
		</section>
	{/each}

	<section class="extra">
		<h2>Verified search engines</h2>
		<p class="extra-sub muted">
			Always allowed, whatever your rules say — their identity is checked by reverse DNS or
			published IP ranges, so an impostor claiming to be one is caught.
		</p>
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
		<h2>Raw tools</h2>
		<p class="extra-sub muted">
			HTTP libraries and scraping frameworks that announce themselves. No verification exists — the
			UA string is all there is — which is exactly why monitor mode and the behavioural layer handle
			them per route rather than by name alone.
		</p>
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
		border-top: 1px solid var(--rule);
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
