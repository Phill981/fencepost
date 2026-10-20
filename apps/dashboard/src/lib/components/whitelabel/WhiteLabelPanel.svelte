<script lang="ts">
	/**
	 * Settings → White-label: branding for agency client reports, with a live
	 * preview. Validates as you type (same rules as the server), saves with
	 * PUT /whitelabel and shows the server's per-field errors if it disagrees.
	 */
	import {
		BrandingSaveError,
		LIMITS,
		brandingView,
		normalizeHex,
		validateBranding,
		whitelabelApi,
		type Branding,
		type BrandingInput,
		type FieldErrors
	} from '$lib/api/whitelabel';
	import BrandPreview from './BrandPreview.svelte';
	import { t } from '$lib/i18n';
	import UpgradeHint from '$lib/components/UpgradeHint.svelte';
	import { lockedFor } from '$lib/plans/store.svelte';

	const locked = $derived(lockedFor('white_label'));
	let loaded = $state<Branding | null>(null);
	let loadError = $state('');
	let draft: BrandingInput = $state({
		displayName: null,
		logoUrl: null,
		accentColor: null,
		footerText: null,
		hideBadge: false
	});
	let serverErrors: FieldErrors = $state({});
	let saving = $state(false);
	let message = $state('');
	let saveError = $state('');

	$effect(() => {
		whitelabelApi
			.get()
			.then((b) => {
				loaded = b;
				draft = {
					displayName: b.displayName,
					logoUrl: b.logoUrl,
					accentColor: b.accentColor,
					footerText: b.footerText,
					hideBadge: b.hideBadge
				};
			})
			.catch(() => (loadError = t('wl.loadFailed')));
	});

	const view = $derived(loaded ? brandingView(draft, loaded.plan, loaded.orgName) : null);
	const errors = $derived<FieldErrors>({
		...validateBranding(draft, loaded?.canHideBadge ?? false),
		...serverErrors
	});
	const hasErrors = $derived(Object.keys(errors).length > 0);
	const pickerValue = $derived(normalizeHex(draft.accentColor ?? '') ?? '#2563eb');

	function edit<K extends keyof BrandingInput>(key: K, value: BrandingInput[K]) {
		draft = { ...draft, [key]: value };
		serverErrors = {};
		message = '';
		saveError = '';
	}

	async function save() {
		if (!loaded || hasErrors) return;
		saving = true;
		message = '';
		saveError = '';
		try {
			loaded = await whitelabelApi.save(draft);
			draft = {
				displayName: loaded.displayName,
				logoUrl: loaded.logoUrl,
				accentColor: loaded.accentColor,
				footerText: loaded.footerText,
				hideBadge: loaded.hideBadge
			};
			message = t('wl.saved');
		} catch (err) {
			if (err instanceof BrandingSaveError) {
				serverErrors = err.errors;
				saveError = err.message;
			} else saveError = t('wl.saveFailed');
		} finally {
			saving = false;
		}
	}
</script>

<section class="panel section" id="white-label">
	<h2>
		{t('wl.title')}
		{#if loaded?.demo}<span class="demo mono">{t('wl.demo')}</span>{/if}
	</h2>
	{#if locked}
		<UpgradeHint feature="white_label" />
	{:else if loaded === null || view === null}
		<p class="muted" role="status">{loadError || t('common.loading')}</p>
	{:else}
		<p class="lead">
			{t('wl.lead')}
		</p>
		<div class="grid">
			<form
				class="form"
				onsubmit={(e) => {
					e.preventDefault();
					save();
				}}
			>
				<label class="field">
					<small>{t('wl.displayName')}</small>
					<input
						class="input"
						maxlength={LIMITS.displayName}
						placeholder={loaded.orgName}
						value={draft.displayName ?? ''}
						oninput={(e) => edit('displayName', e.currentTarget.value || null)}
						aria-invalid={!!errors.displayName}
						aria-describedby={errors.displayName ? 'wl-err-name' : undefined}
					/>
					{#if errors.displayName}<span class="err" id="wl-err-name">{errors.displayName}</span
						>{/if}
				</label>
				<label class="field">
					<small>{t('wl.logoUrl')}</small>
					<input
						class="input mono"
						type="url"
						inputmode="url"
						placeholder="https://cdn.example.com/logo.svg"
						value={draft.logoUrl ?? ''}
						oninput={(e) => edit('logoUrl', e.currentTarget.value || null)}
						aria-invalid={!!errors.logoUrl}
						aria-describedby={errors.logoUrl ? 'wl-err-logo' : undefined}
					/>
					{#if errors.logoUrl}<span class="err" id="wl-err-logo">{errors.logoUrl}</span>{/if}
				</label>
				<div class="field">
					<small id="accent-label">{t('wl.accent')}</small>
					<div class="row">
						<input
							type="color"
							class="swatch"
							aria-label={t('wl.pickAccent')}
							value={pickerValue}
							oninput={(e) => edit('accentColor', e.currentTarget.value)}
						/>
						<input
							class="input mono"
							aria-labelledby="accent-label"
							placeholder="#2563eb"
							value={draft.accentColor ?? ''}
							oninput={(e) => edit('accentColor', e.currentTarget.value || null)}
							aria-invalid={!!errors.accentColor}
							aria-describedby="wl-accent-note"
						/>
					</div>
					{#if errors.accentColor}
						<span class="err" id="wl-accent-note">{errors.accentColor}</span>
					{:else}
						<span class="muted small mono" data-testid="contrast" id="wl-accent-note">
							{t('wl.contrast', {
								white: String(view.contrast.onWhite),
								dark: String(view.contrast.onDark)
							})}
						</span>
						{#each view.contrast.warnings as w (w)}<span class="warn small">{w}</span>{/each}
					{/if}
				</div>
				<label class="field">
					<small
						>{t('wl.footer', {
							n: (draft.footerText ?? '').length,
							max: LIMITS.footerText
						})}</small
					>
					<input
						class="input"
						maxlength={LIMITS.footerText}
						placeholder={t('wl.footerPlaceholder')}
						value={draft.footerText ?? ''}
						oninput={(e) => edit('footerText', e.currentTarget.value || null)}
						aria-invalid={!!errors.footerText}
					/>
					{#if errors.footerText}<span class="err">{errors.footerText}</span>{/if}
				</label>
				<label class="check">
					<input
						type="checkbox"
						checked={draft.hideBadge}
						disabled={!loaded.canHideBadge && !draft.hideBadge}
						onchange={(e) => edit('hideBadge', e.currentTarget.checked)}
					/>
					{t('wl.hideBadge')}
					{#if !loaded.canHideBadge}<span class="muted small">{t('wl.agencyPlan')}</span>{/if}
				</label>
				{#if errors.hideBadge}<span class="err">{errors.hideBadge}</span>{/if}
				<div class="actions">
					<button class="btn btn-primary" type="submit" disabled={saving || hasErrors}>
						{saving ? t('common.saving') : t('wl.saveBranding')}
					</button>
					{#if message}<span class="ok small" role="status">{message}</span>{/if}
					{#if saveError}<span class="err" role="alert">{saveError}</span>{/if}
				</div>
			</form>
			<BrandPreview
				displayName={view.effective.displayName}
				logoUrl={draft.logoUrl}
				accentColor={view.effective.accentColor}
				footerText={draft.footerText}
				showBadge={view.effective.showBadge}
			/>
		</div>
	{/if}
</section>

<style>
	.section h2 {
		margin-bottom: 12px;
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.lead {
		font-size: var(--text-sm);
		margin-bottom: 12px;
		max-width: 72ch;
	}
	.grid {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: var(--gutter);
		align-items: start;
	}
	.form {
		display: flex;
		flex-direction: column;
		gap: 10px;
		min-width: 0;
	}
	.field {
		display: flex;
		flex-direction: column;
		gap: 2px;
		min-width: 0;
	}
	.field .input {
		width: 100%;
	}
	.row {
		display: flex;
		gap: 6px;
		align-items: center;
	}
	.swatch {
		width: 32px;
		height: 28px;
		padding: 0;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: none;
		flex: none;
	}
	.check {
		display: flex;
		align-items: center;
		gap: 6px;
		font-size: var(--text-sm);
	}
	.actions {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 10px;
	}
	.muted {
		color: var(--ink-2);
	}
	.small,
	.err,
	.warn,
	.ok {
		font-size: var(--text-xs);
	}
	.err {
		color: var(--block);
	}
	.warn {
		color: var(--warn);
	}
	.ok {
		color: var(--ink-2);
	}
	.demo {
		font-size: var(--text-xs);
		font-weight: 400;
		color: var(--warn);
	}
	@media (max-width: 760px) {
		.grid {
			grid-template-columns: minmax(0, 1fr);
		}
	}
</style>
