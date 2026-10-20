<script lang="ts">
	import { localHref } from '$lib/marketing/lang';
	import { goto } from '$app/navigation';
	import { PAGES } from './content';
	import { buildIndex, hitHref, searchDocs } from './search';
	import { i18n, t } from '$lib/i18n';
	import { FULL_DE } from './de';

	// German headings in German, so a German query finds them (anchors stay the same).
	const index = $derived(
		buildIndex(i18n.locale === 'de' ? PAGES.map((p) => FULL_DE[p.slug] ?? p) : PAGES)
	);

	let query = $state('');
	let active = $state(0);
	let open = $state(false);
	const hits = $derived(searchDocs(index, query));

	function onkeydown(e: KeyboardEvent) {
		if (e.key === 'ArrowDown') {
			e.preventDefault();
			active = Math.min(active + 1, hits.length - 1);
		} else if (e.key === 'ArrowUp') {
			e.preventDefault();
			active = Math.max(active - 1, 0);
		} else if (e.key === 'Enter' && hits[active]) {
			e.preventDefault();
			pick(hitHref(hits[active]));
		} else if (e.key === 'Escape') {
			query = '';
			open = false;
		}
	}

	function pick(href: string) {
		query = '';
		open = false;
		goto(localHref(href));
	}
</script>

<div class="search">
	<input
		class="input"
		type="search"
		placeholder={t('docs.search')}
		aria-label={t('docs.search')}
		role="combobox"
		aria-expanded={open && !!query.trim()}
		aria-controls="docs-results"
		aria-autocomplete="list"
		aria-activedescendant={open && query.trim() && hits[active] ? `docs-hit-${active}` : undefined}
		autocomplete="off"
		bind:value={query}
		oninput={() => {
			active = 0;
			open = true;
		}}
		onfocus={() => (open = true)}
		onblur={() => setTimeout(() => (open = false), 150)}
		{onkeydown}
	/>
	{#if open && query.trim()}
		<ul class="results panel" id="docs-results" role="listbox" aria-label={t('docs.results')}>
			{#each hits as hit, i (hitHref(hit))}
				<li role="option" id="docs-hit-{i}" aria-selected={i === active}>
					<a
						href={localHref(hitHref(hit))}
						class:active={i === active}
						onmousedown={(e) => {
							e.preventDefault();
							pick(hitHref(hit));
						}}
					>
						<span class="hit-title">{hit.heading ?? hit.pageTitle}</span>
						{#if hit.heading}<span class="muted">{hit.pageTitle}</span>{/if}
					</a>
				</li>
			{:else}
				<li class="empty muted" role="option" aria-selected="false" aria-disabled="true">
					{t('docs.noMatches')}
				</li>
			{/each}
		</ul>
	{/if}
</div>

<style>
	.search {
		position: relative;
	}
	.input {
		width: 100%;
	}
	.results {
		position: absolute;
		z-index: 5;
		top: 42px;
		left: 0;
		width: 300px;
		max-height: 360px;
		overflow-y: auto;
		margin: 0;
		padding: 6px;
		list-style: none;
		background: var(--surface);
		border-radius: 12px;
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-md);
		animation: pop-in var(--dur-fast) var(--ease) both;
	}
	.results a {
		display: flex;
		flex-direction: column;
		gap: 1px;
		padding: 8px 10px;
		border-radius: 8px;
		text-decoration: none;
	}
	.results a.active,
	.results a:hover {
		background: var(--ink-soft);
	}
	.hit-title {
		font-size: var(--text-sm);
		font-weight: 500;
	}
	.results .muted {
		font-size: var(--text-xs);
	}
	.empty {
		padding: 6px 8px;
	}
</style>
