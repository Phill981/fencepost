<script lang="ts">
	/* Blocks the app until the signed-in user accepted every material change to
	   the terms or the privacy policy (one consent row per document). */
	import { focusTrap } from '$lib/a11y/focusTrap';
	import { siteHref } from '$lib/hosts';
	import { i18n, t } from '$lib/i18n';
	import { fmtDate } from '$lib/utils/format';
	import { acceptConsent, pendingConsents, type PendingDoc } from './reaccept';

	let { onsignout }: { onsignout: () => void } = $props();

	let pending: PendingDoc[] = $state([]);
	let busy = $state(false);
	let error = $state('');

	void pendingConsents().then((p) => (pending = p));

	const lang = $derived(i18n.locale === 'de' ? 'de' : 'en');

	async function accept() {
		busy = true;
		error = '';
		try {
			for (const p of pending) await acceptConsent(p.document, p.version);
			pending = [];
		} catch {
			error = t('legalLive.acceptFailed');
		} finally {
			busy = false;
		}
	}
</script>

{#if pending.length}
	<div class="scrim">
		<div
			class="modal panel"
			role="dialog"
			aria-modal="true"
			aria-labelledby="reaccept-title"
			use:focusTrap={{ initial: '.btn-primary' }}
		>
			<h2 id="reaccept-title">{t('legalLive.title')}</h2>
			<p>{t('legalLive.lede')}</p>
			{#each pending as p (p.document)}
				<section class="doc">
					<h3>
						<a href={siteHref(`/legal/${p.document}?lang=${lang}`)} target="_blank" rel="noopener"
							>{p.title[lang] ?? p.document}</a
						>
					</h3>
					<p class="muted">
						{t('legalLive.version', {
							version: p.version,
							date: p.effective_at ? fmtDate(p.effective_at) : '—'
						})}
					</p>
					{#if p.summary[lang] ?? p.summary.de ?? p.summary.en}
						<p class="summary">{p.summary[lang] ?? p.summary.de ?? p.summary.en}</p>
					{/if}
				</section>
			{/each}
			{#if error}<p role="alert">{error}</p>{/if}
			<div class="actions">
				<button type="button" class="btn btn-primary" disabled={busy} onclick={accept}
					>{t('legalLive.accept')}</button
				>
				<button type="button" class="btn btn-ghost" onclick={onsignout}
					>{t('legalLive.signOut')}</button
				>
			</div>
		</div>
	</div>
{/if}

<style>
	.scrim {
		position: fixed;
		inset: 0;
		z-index: 200;
		display: grid;
		place-items: center;
		background: color-mix(in srgb, var(--ink) 35%, transparent);
		backdrop-filter: blur(6px);
	}
	.modal {
		width: 560px;
		max-width: calc(100vw - 48px);
		max-height: calc(100vh - 48px);
		overflow: auto;
		padding: 28px;
		box-shadow: var(--shadow-lg);
	}
	h2 {
		margin: 0 0 8px;
		font-size: var(--text-xl);
		font-weight: 600;
	}
	.doc {
		border-top: 1px solid var(--border);
		padding-top: 12px;
		margin-top: 12px;
	}
	h3 {
		margin: 0 0 4px;
		font-size: var(--text-md);
	}
	.summary {
		border-left: 3px solid var(--accent);
		padding-left: 12px;
		white-space: pre-line;
	}
	.actions {
		display: flex;
		gap: 8px;
		margin-top: 20px;
	}
</style>
