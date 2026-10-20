<script lang="ts">
	import { onMount, tick } from 'svelte';
	import { ApiError, mfaApi, type MfaEnrollment, type MfaStatus } from '$lib/api/auth';
	import { session } from '$lib/auth/session.svelte';
	import FormField, { describedBy } from '$lib/components/auth/FormField.svelte';
	import { t } from '$lib/i18n';

	/** Called once two-factor is on and the recovery codes were acknowledged. */
	let { ondone }: { ondone?: () => void } = $props();

	/* Settings → Two-factor authentication over /auth/mfa/*: QR + manual key,
	   verify a code, the recovery codes shown exactly once, new codes, off. */
	type View =
		| { kind: 'idle' }
		| { kind: 'enroll'; enrollment: MfaEnrollment }
		| { kind: 'codes'; codes: string[] }
		| { kind: 'disable' }
		| { kind: 'regenerate' };

	let status: MfaStatus | null = $state(null);
	let view: View = $state({ kind: 'idle' });
	let code = $state('');
	let busy = $state(false);
	let error = $state('');
	let notice = $state('');
	let copied = $state('');
	let codeInput: HTMLInputElement | undefined = $state();

	async function refresh() {
		try {
			status = await mfaApi.status();
		} catch {
			status = null;
		}
	}
	onMount(refresh);

	async function focusCode() {
		await tick();
		codeInput?.focus();
	}

	async function run(fn: () => Promise<void>) {
		busy = true;
		error = '';
		try {
			await fn();
		} catch (e) {
			error =
				e instanceof ApiError && (e.status === 400 || e.status === 401 || e.status === 422)
					? t('mfa.badCode')
					: e instanceof ApiError && e.status === 429
						? t('auth.tooMany')
						: e instanceof ApiError
							? e.message
							: t('auth.genericError');
		} finally {
			busy = false;
		}
	}

	const start = () =>
		run(async () => {
			notice = '';
			const enrollment = await mfaApi.enroll();
			view = { kind: 'enroll', enrollment };
			code = '';
			void focusCode();
		});

	const activate = (e: SubmitEvent) => {
		e.preventDefault();
		return run(async () => {
			const res = await mfaApi.activate(code.trim());
			view = { kind: 'codes', codes: res.recovery_codes };
			if (session.me) session.me.mfa_enabled = true;
			code = '';
			await refresh();
		});
	};

	const disable = (e: SubmitEvent) => {
		e.preventDefault();
		return run(async () => {
			await mfaApi.disable(code.trim());
			view = { kind: 'idle' };
			if (session.me) session.me.mfa_enabled = false;
			notice = t('mfa.turnedOff');
			code = '';
			await refresh();
		});
	};

	const regenerate = (e: SubmitEvent) => {
		e.preventDefault();
		return run(async () => {
			const res = await mfaApi.recoveryCodes(code.trim());
			view = { kind: 'codes', codes: res.recovery_codes };
			code = '';
			await refresh();
		});
	};

	async function copy(text: string, what: string) {
		try {
			await navigator.clipboard.writeText(text);
			copied = what;
			setTimeout(() => (copied = ''), 2000);
		} catch {
			copied = '';
		}
	}

	function download(codes: string[]) {
		const blob = new Blob([`Fencepost recovery codes\n\n${codes.join('\n')}\n`], {
			type: 'text/plain'
		});
		const a = document.createElement('a');
		a.href = URL.createObjectURL(blob);
		a.download = 'fencepost-recovery-codes.txt';
		a.click();
		URL.revokeObjectURL(a.href);
	}

	function done() {
		view = { kind: 'idle' };
		notice = t('mfa.turnedOn');
		ondone?.();
	}
	function cancel() {
		view = { kind: 'idle' };
		code = '';
		error = '';
	}
</script>

<section
	id="two-factor"
	class="col-span-12 panel section acct"
	aria-labelledby="settings-mfa"
	data-testid="mfa-section"
>
	<div class="head">
		<div>
			<h2 id="settings-mfa">{t('mfa.title')}</h2>
			<p class="muted">{t('mfa.lede')}</p>
			{#if session.me?.is_admin}<p class="muted small">{t('mfa.adminNeeds')}</p>{/if}
		</div>
		{#if status}
			<span class="badge {status.enabled ? 'badge-allow' : 'badge-ink'}"
				>{status.enabled ? t('mfa.on') : t('mfa.off')}</span
			>
		{/if}
	</div>

	{#if view.kind === 'enroll'}
		<div class="enroll">
			<img class="qr" src={view.enrollment.qr_svg} alt={t('mfa.qrAlt')} width="168" height="168" />
			<div class="enroll-body">
				<p>{t('mfa.scan')}</p>
				<p class="muted small">{t('mfa.manual')}</p>
				<div class="secret">
					<code class="mono" data-testid="mfa-secret">{view.enrollment.secret}</code>
					<button
						type="button"
						class="btn btn-sm"
						onclick={() => view.kind === 'enroll' && copy(view.enrollment.secret, 'key')}
						>{copied === 'key' ? t('common.copied') : t('mfa.copyKey')}</button
					>
				</div>
				<form onsubmit={activate} novalidate>
					<FormField id="mfa-code" label={t('mfa.code')} error={error || null}>
						<input
							bind:this={codeInput}
							id="mfa-code"
							class="input mono code"
							bind:value={code}
							autocomplete="one-time-code"
							inputmode="numeric"
							maxlength="6"
							aria-invalid={!!error}
							aria-describedby={describedBy('mfa-code', null, error)}
						/>
					</FormField>
					<div class="row">
						<button class="btn btn-primary" type="submit" disabled={busy || code.trim().length < 6}
							>{t('mfa.verify')}</button
						>
						<button class="btn" type="button" onclick={cancel}>{t('mfa.cancel')}</button>
					</div>
				</form>
			</div>
		</div>
	{:else if view.kind === 'codes'}
		<div class="codes-box" role="region" aria-labelledby="mfa-codes-title">
			<h3 id="mfa-codes-title">{t('mfa.codesTitle')}</h3>
			<p class="muted small">{t('mfa.codesLede')}</p>
			<ul class="codes mono" data-testid="mfa-recovery-codes">
				{#each view.codes as c (c)}<li>{c}</li>{/each}
			</ul>
			<div class="row">
				<button
					type="button"
					class="btn"
					onclick={() => view.kind === 'codes' && copy(view.codes.join('\n'), 'codes')}
					>{copied === 'codes' ? t('common.copied') : t('mfa.copyCodes')}</button
				>
				<button
					type="button"
					class="btn"
					onclick={() => view.kind === 'codes' && download(view.codes)}
					>{t('mfa.downloadCodes')}</button
				>
				<button type="button" class="btn btn-primary" onclick={done}>{t('mfa.codesSaved')}</button>
			</div>
		</div>
	{:else if view.kind === 'disable' || view.kind === 'regenerate'}
		<form onsubmit={view.kind === 'disable' ? disable : regenerate} novalidate class="confirm">
			<p class="muted small">
				{view.kind === 'disable' ? t('mfa.disableLede') : t('mfa.regenerateLede')}
			</p>
			<FormField
				id="mfa-confirm"
				label={view.kind === 'disable' ? t('mfa.disableCode') : t('mfa.code')}
				error={error || null}
			>
				<input
					bind:this={codeInput}
					id="mfa-confirm"
					class="input mono code"
					bind:value={code}
					autocomplete="one-time-code"
					maxlength="32"
					aria-invalid={!!error}
					aria-describedby={describedBy('mfa-confirm', null, error)}
				/>
			</FormField>
			<div class="row">
				<button
					class="btn {view.kind === 'disable' ? 'btn-danger' : 'btn-primary'}"
					type="submit"
					disabled={busy || code.trim().length < 6}
					>{view.kind === 'disable' ? t('mfa.confirmDisable') : t('mfa.confirmRegenerate')}</button
				>
				<button class="btn" type="button" onclick={cancel}>{t('mfa.cancel')}</button>
			</div>
		</form>
	{:else if status}
		{#if status.enabled}
			<p class="small">{t('mfa.codesLeft', { count: status.recovery_codes_remaining })}</p>
			<div class="row">
				<button
					type="button"
					class="btn"
					onclick={() => {
						view = { kind: 'regenerate' };
						code = '';
						error = '';
						void focusCode();
					}}>{t('mfa.regenerate')}</button
				>
				<button
					type="button"
					class="btn btn-danger"
					onclick={() => {
						view = { kind: 'disable' };
						code = '';
						error = '';
						void focusCode();
					}}>{t('mfa.disable')}</button
				>
			</div>
		{:else}
			<button type="button" class="btn btn-primary" disabled={busy} onclick={start}
				>{t('mfa.enable')}</button
			>
		{/if}
		{#if error && view.kind === 'idle'}<p class="error" role="alert">{error}</p>{/if}
	{/if}
	<p class="status" role="status">{notice}</p>
</section>

<style>
	.head {
		display: flex;
		justify-content: space-between;
		align-items: flex-start;
		gap: 12px;
		margin-bottom: 14px;
	}
	.head h2 {
		margin-bottom: 4px;
	}
	.small {
		font-size: var(--text-sm);
	}
	.row {
		display: flex;
		gap: 10px;
		flex-wrap: wrap;
	}
	.enroll {
		display: grid;
		grid-template-columns: 184px minmax(0, 1fr);
		gap: 24px;
		align-items: start;
	}
	.qr {
		padding: 8px;
		border-radius: var(--radius);
		background: #fff;
		border: 1px solid var(--border);
	}
	.enroll-body p {
		margin: 0 0 8px;
	}
	.secret {
		display: flex;
		align-items: center;
		gap: 10px;
		padding: 10px 12px;
		margin-bottom: 16px;
		border-radius: var(--radius);
		background: var(--bg-panel);
	}
	.secret code {
		flex: 1;
		word-break: break-all;
	}
	.code {
		max-width: 220px;
		letter-spacing: 0.08em;
	}
	.codes-box h3 {
		font-size: var(--text-md);
		font-weight: 600;
		margin-bottom: 4px;
	}
	.codes {
		display: grid;
		grid-template-columns: repeat(5, max-content);
		gap: 8px 20px;
		list-style: none;
		margin: 14px 0 16px;
		padding: 14px 16px;
		border-radius: var(--radius);
		background: var(--bg-panel);
		font-size: var(--text-sm);
	}
	.confirm {
		max-width: 440px;
	}
	.status {
		margin: 10px 0 0;
		font-size: var(--text-xs);
		color: var(--accent-text);
	}
	.status:empty {
		margin: 0;
	}
</style>
