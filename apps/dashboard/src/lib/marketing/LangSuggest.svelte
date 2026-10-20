<script lang="ts">
	import { onMount } from 'svelte';
	import { chooseLocale } from '$lib/auth/locale';
	import { preferredLocale, translate, type Locale } from '$lib/i18n';

	// A localized page keeps the language of its URL. When the visitor's own
	// language (stored choice, else the browser's) is the other one, offer the
	// twin page; never redirect. Browser-only, so the prerendered HTML is the
	// same for everyone. Dismissing hides it in this browser for good.
	let { lang, hrefs }: { lang: Locale; hrefs: Record<Locale, string> } = $props();

	const KEY = 'fencepost-lang-hint';
	let mounted = $state(false);
	let dismissed = $state(false);
	let pref = $state<Locale>('en');
	const other = $derived(mounted && !dismissed && pref !== lang ? pref : null);

	onMount(() => {
		try {
			dismissed = localStorage.getItem(KEY) === '1';
		} catch {
			/* storage blocked: show it, dismissing then lasts for this view */
		}
		mounted = true;
	});

	// Re-read on every page: a click on the language switch stores a new choice.
	$effect(() => {
		void lang;
		pref = preferredLocale();
	});

	function dismiss() {
		dismissed = true;
		try {
			localStorage.setItem(KEY, '1');
		} catch {
			/* storage blocked */
		}
	}
</script>

{#if other}
	<aside class="lang-hint" lang={other} aria-label={translate(other, 'site.langHintLabel')}>
		<div class="inner">
			<span>{translate(other, 'site.langHint')}</span>
			<a href={hrefs[other]} hreflang={other} onclick={() => other && void chooseLocale(other)}
				>{translate(other, 'site.langHintGo')} &rarr;</a
			>
			<button type="button" class="btn btn-ghost btn-sm" onclick={dismiss}
				>{translate(other, 'site.langHintDismiss')}</button
			>
		</div>
	</aside>
{/if}

<style>
	.lang-hint {
		background: var(--accent-soft);
		border-bottom: 1px solid var(--border);
		font-size: var(--text-sm);
		color: var(--ink);
	}
	.inner {
		max-width: 1120px;
		margin: 0 auto;
		padding: 8px 24px;
		display: flex;
		align-items: center;
		gap: 16px;
	}
	.inner a {
		color: var(--accent-text);
		font-weight: 500;
	}
	.inner button {
		margin-left: auto;
	}
</style>
