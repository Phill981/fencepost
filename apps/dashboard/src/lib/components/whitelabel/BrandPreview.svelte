<script lang="ts">
	/**
	 * Live preview of the client report's header and first stat block.
	 *
	 * It imitates the printed document, so it is always light: the report is a
	 * white page in every theme. Sample numbers are labelled as such. The logo
	 * only renders when its URL already passes the https-only rule.
	 */
	import { DEFAULT_ACCENT, normalizeHex, validateLogoUrl } from '$lib/api/whitelabel';
	import { t } from '$lib/i18n';
	import { fmtPct } from '$lib/utils/format';

	let {
		displayName,
		logoUrl,
		accentColor,
		footerText,
		showBadge
	}: {
		displayName: string;
		logoUrl: string | null;
		accentColor: string | null;
		footerText: string | null;
		showBadge: boolean;
	} = $props();

	const accent = $derived(normalizeHex(accentColor ?? '') ?? DEFAULT_ACCENT);
	const logo = $derived(logoUrl && !validateLogoUrl(logoUrl) ? logoUrl.trim() : null);
	const SAMPLE = [
		{ w: 53.8, c: '#64748b' },
		{ w: 14.1, c: '#22c55e' },
		{ w: 21.7, c: '#3b82f6' },
		{ w: 8.9, c: '#f59e0b' },
		{ w: 1.5, c: '#a855f7' }
	];
</script>

<figure class="preview" style:--brand={accent} aria-label={t('wl.preview')}>
	<header>
		{#if logo}<img src={logo} alt="" referrerpolicy="no-referrer" />{/if}
		<div>
			<strong class="name">{displayName}</strong>
			<small>{t('wl.previewSub')}</small>
		</div>
	</header>
	<p class="site">example.com <span class="sample">{t('wl.sample')}</span></p>
	<p class="headline"><b>{fmtPct(46.2)}</b> {t('wl.previewHeadline')}</p>
	<div class="bar" aria-hidden="true">
		{#each SAMPLE as s (s.c)}<span style:width="{s.w}%" style:background={s.c}></span>{/each}
	</div>
	<footer>
		<span class="footer-text">{footerText ?? ''}</span>
		{#if showBadge}<span class="fp-badge" data-badge="fencepost">{t('wl.poweredBy')}</span>{/if}
	</footer>
</figure>

<style>
	.preview {
		margin: 0;
		background: #ffffff;
		color: #111827;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		padding: 14px 16px;
		font-size: 12px;
		min-width: 0;
	}
	header {
		display: flex;
		align-items: center;
		gap: 10px;
		padding-bottom: 8px;
		border-bottom: 3px solid var(--brand);
	}
	img {
		max-height: 28px;
		max-width: 110px;
		object-fit: contain;
	}
	.name {
		display: block;
		font-size: 14px;
		overflow-wrap: anywhere;
	}
	small {
		color: #4b5563;
	}
	.site {
		margin: 10px 0 0;
		font-weight: 600;
		color: var(--brand);
		font-size: 14px;
	}
	.sample {
		font-weight: 400;
		font-size: 10px;
		color: #4b5563;
		border: 1px dashed #d1d5db;
		border-radius: 3px;
		padding: 0 4px;
		margin-left: 4px;
	}
	.headline {
		margin: 4px 0 8px;
	}
	.headline b {
		font-size: 20px;
		color: var(--brand);
	}
	.bar {
		display: flex;
		height: 8px;
		border-radius: 4px;
		overflow: hidden;
		background: #e5e7eb;
	}
	.bar span {
		display: block;
		height: 100%;
	}
	footer {
		display: flex;
		justify-content: space-between;
		gap: 8px;
		margin-top: 12px;
		padding-top: 6px;
		border-top: 1px solid #e5e7eb;
		color: #4b5563;
		font-size: 11px;
	}
	.footer-text {
		overflow-wrap: anywhere;
	}
	.fp-badge {
		white-space: nowrap;
	}
</style>
