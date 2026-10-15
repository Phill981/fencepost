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
			.catch(
				() => (loadError = 'Could not load white-label settings. Owner or admin role required.')
			);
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
			message = 'Saved. New client reports use this branding.';
		} catch (err) {
			if (err instanceof BrandingSaveError) {
				serverErrors = err.errors;
				saveError = err.message;
			} else saveError = 'Could not save. Owner or admin role required.';
		} finally {
			saving = false;
		}
	}
</script>

<section class="panel section" id="white-label">
	<h2>
		White-label
		{#if loaded?.demo}<span class="demo mono">demo</span>{/if}
	</h2>
	{#if loaded === null || view === null}
		<p class="muted">{loadError || 'Loading…'}</p>
	{:else}
		<p class="lead">
			Brand the client reports you send from Portfolio → Client report. These reports are for your
			customers and include exact request counts and top pages, unlike the anonymized public report.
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
					<small>Display name</small>
					<input
						class="input"
						maxlength={LIMITS.displayName}
						placeholder={loaded.orgName}
						value={draft.displayName ?? ''}
						oninput={(e) => edit('displayName', e.currentTarget.value || null)}
						aria-invalid={!!errors.displayName}
					/>
					{#if errors.displayName}<span class="err">{errors.displayName}</span>{/if}
				</label>
				<label class="field">
					<small>Logo URL (https only)</small>
					<input
						class="input mono"
						type="url"
						inputmode="url"
						placeholder="https://cdn.example.com/logo.svg"
						value={draft.logoUrl ?? ''}
						oninput={(e) => edit('logoUrl', e.currentTarget.value || null)}
						aria-invalid={!!errors.logoUrl}
					/>
					{#if errors.logoUrl}<span class="err">{errors.logoUrl}</span>{/if}
				</label>
				<div class="field">
					<small id="accent-label">Accent colour</small>
					<div class="row">
						<input
							type="color"
							class="swatch"
							aria-label="Pick accent colour"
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
						/>
					</div>
					{#if errors.accentColor}
						<span class="err">{errors.accentColor}</span>
					{:else}
						<span class="muted small mono" data-testid="contrast">
							{view.contrast.onWhite}:1 on white · {view.contrast.onDark}:1 on dark
						</span>
						{#each view.contrast.warnings as w (w)}<span class="warn small">{w}</span>{/each}
					{/if}
				</div>
				<label class="field">
					<small>Footer text ({(draft.footerText ?? '').length}/{LIMITS.footerText})</small>
					<input
						class="input"
						maxlength={LIMITS.footerText}
						placeholder="Questions? hello@youragency.com"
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
					Hide “Powered by Fencepost”
					{#if !loaded.canHideBadge}<span class="muted small">(Scale plan)</span>{/if}
				</label>
				{#if errors.hideBadge}<span class="err">{errors.hideBadge}</span>{/if}
				<div class="actions">
					<button class="btn btn-primary" type="submit" disabled={saving || hasErrors}>
						{saving ? 'Saving…' : 'Save branding'}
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
	.section {
		padding: var(--gutter);
	}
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
		border: 1px solid var(--rule);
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
