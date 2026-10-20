<script lang="ts">
	import { t } from '$lib/i18n';
	import {
		LAYERS,
		PRESETS,
		SAMPLE_RULE,
		band,
		earlyScore,
		familyLabel,
		score,
		verdict,
		type LayerId
	} from './detection-demo';

	// Pick a request, watch the layers fire. Everything is derived from the
	// documented seed weights; nothing here calls the API.
	let presetId = $state(PRESETS[0].id);
	let enforce = $state(false);

	const preset = $derived(PRESETS.find((p) => p.id === presetId) ?? PRESETS[0]);
	const total = $derived(score(preset));
	const early = $derived(earlyScore(preset));
	const result = $derived(verdict(preset));
	const bandId = $derived(band(total));

	const isLate = (id: LayerId) => id === 'late' || id === 'reputation';

	type LayerState = 'fired' | 'neutral' | 'skipped';
	const stateOf = (id: LayerId): LayerState => {
		if (isLate(id) && preset.lateSkip) return 'skipped';
		return (preset.evidence[id]?.length ?? 0) > 0 ? 'fired' : 'neutral';
	};

	const BADGE = { allow: 'badge-allow', limit: 'badge-warn', block: 'badge-block' } as const;
	const ACTION_KEY = {
		allow: 'home.v.allow',
		limit: 'home.v.limit',
		block: 'home.v.block'
	} as const;
</script>

<div class="demo">
	<!-- ---------------------------- the stack ---------------------------- -->
	<ol class="stack" aria-label={t('home.demo.stackLabel')}>
		{#each LAYERS as id, i (id)}
			{@const state = stateOf(id)}
			<li class="layer panel" class:fired={state === 'fired'} class:skipped={state === 'skipped'}>
				<div class="layer-head">
					<span class="layer-n mono">{i + 1}</span>
					<div>
						<h3>{t(`home.demo.layer.${id}.title`)}</h3>
						<p class="layer-body">{t(`home.demo.layer.${id}.body`)}</p>
					</div>
				</div>
				<ul class="signals mono">
					{#if state === 'skipped'}
						<li class="sig-note">
							{preset.lateSkip === 'identity'
								? t('home.demo.state.skippedIdentity')
								: t('home.demo.state.skippedScore', { n: early })}
						</li>
					{:else if state === 'neutral'}
						<li class="sig-note">{t('home.demo.state.neutral')}</li>
					{:else}
						{#each preset.evidence[id] ?? [] as e (e.label)}
							<li>
								<span class="sig-w" class:neg={e.weight < 0}
									>{e.weight > 0 ? '+' : ''}{e.weight}</span
								>
								<span>{t(e.label)}</span>
							</li>
						{/each}
					{/if}
				</ul>
			</li>
		{/each}
	</ol>

	<!-- ------------------------ request + verdict ------------------------ -->
	<div class="side">
		<fieldset class="presets">
			<legend>{t('home.demo.pick')}</legend>
			<div class="chips">
				{#each PRESETS as p (p.id)}
					<label class="chip" class:on={presetId === p.id}>
						<input type="radio" name="demo-preset" value={p.id} bind:group={presetId} />
						{t(`home.demo.preset.${p.id}`)}
					</label>
				{/each}
			</div>
		</fieldset>

		<dl class="request panel-inset mono">
			<div>
				<dt>{t('home.demo.ua')}</dt>
				<dd>{preset.ua}</dd>
			</div>
			<div>
				<dt>{t('home.demo.ipLabel')}</dt>
				<dd>{preset.ip} <span class="muted">· {t(preset.ipNote)}</span></dd>
			</div>
			<div>
				<dt>{t('home.demo.route')}</dt>
				<dd>{preset.route}</dd>
			</div>
		</dl>

		<div class="result panel" aria-live="polite">
			<div class="score-row">
				<span class="label">{t('home.demo.score')}</span>
				<span class="mono score-n">{total}</span>
				<span class="band mono">{t(`home.demo.band.${bandId}`)}</span>
			</div>
			<div class="meter" aria-hidden="true">
				<span class="meter-fill" style:width="{total}%"></span>
				<span class="tick" style:left="20%"></span>
				<span class="tick" style:left="60%"></span>
				<span class="tick" style:left="85%"></span>
			</div>
			<div class="kv">
				<span class="label">{t('home.demo.family')}</span>
				<span class="mono">{familyLabel(preset)}</span>
				<span class="badge" class:badge-allow={preset.verified}
					>{preset.verified ? t('home.demo.verified') : t('home.demo.unverified')}</span
				>
			</div>
			<div class="kv">
				<span class="label">{t('home.demo.policy')}</span>
				<span class="mono policy">{SAMPLE_RULE.pattern} · {t('home.demo.ruleLabel')}</span>
			</div>
			<fieldset class="mode">
				<legend class="label">{t('home.demo.modeLabel')}</legend>
				<label class="opt" class:on={!enforce}
					><input
						type="radio"
						name="demo-mode"
						checked={!enforce}
						onchange={() => (enforce = false)}
					/>{t('mkt.monitor')}</label
				>
				<label class="opt" class:on={enforce}
					><input
						type="radio"
						name="demo-mode"
						checked={enforce}
						onchange={() => (enforce = true)}
					/>{t('mkt.enforce')}</label
				>
			</fieldset>
			<div class="verdict">
				{#if enforce}
					<span class="badge {BADGE[result.action]}">{t(ACTION_KEY[result.action])}</span>
					<span class="mono status">HTTP {result.status}</span>
				{:else}
					<span class="badge monitor">{t('mkt.monitor')}</span>
					<span class="would-have"
						>{t('home.demo.would', { action: t(ACTION_KEY[result.action]) })}</span
					>
					<span class="mono status">HTTP 200</span>
				{/if}
				<p class="reason muted">{t(result.reason)}</p>
			</div>
		</div>
		<p class="muted note">
			{t('home.demo.note')} <a href="/docs/detection">{t('home.demo.docs')}</a>
		</p>
	</div>
</div>

<style>
	.demo {
		display: grid;
		grid-template-columns: minmax(0, 6fr) minmax(0, 5fr);
		gap: 24px;
		align-items: start;
	}
	h3 {
		font-size: var(--text-md);
		font-weight: 600;
		margin: 0 0 2px;
	}

	/* ------------------------------ stack ------------------------------ */
	.stack {
		list-style: none;
		margin: 0;
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.layer {
		padding: 10px 12px;
		border-left-width: 3px;
		transition: border-color 0.2s ease;
	}
	.layer.fired {
		border-left-color: var(--accent);
	}
	.layer.skipped {
		border-style: dashed;
		color: var(--ink-2);
	}
	.layer-head {
		display: flex;
		gap: 10px;
		align-items: flex-start;
	}
	.layer-n {
		flex: none;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 22px;
		height: 22px;
		font-size: var(--text-xs);
		color: var(--ink-2);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--bg-inset);
	}
	.layer.fired .layer-n {
		color: var(--on-accent);
		background: var(--accent);
		border-color: var(--accent);
	}
	.layer-body {
		margin: 0;
		font-size: var(--text-sm);
		color: var(--ink-2);
	}
	.signals {
		list-style: none;
		margin: 8px 0 0 32px;
		padding: 0;
		font-size: var(--text-xs);
		display: flex;
		flex-direction: column;
		gap: 3px;
	}
	.signals li {
		display: flex;
		gap: 8px;
		align-items: baseline;
	}
	.sig-w {
		flex: none;
		min-width: 3ch;
		text-align: right;
		color: var(--warn);
		font-weight: 600;
	}
	.sig-w.neg {
		color: var(--accent);
	}
	.sig-note {
		color: var(--ink-2);
		font-style: italic;
	}

	/* ------------------------------ side ------------------------------ */
	.side {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	fieldset {
		border: none;
		margin: 0;
		padding: 0;
		min-width: 0;
	}
	legend,
	.label {
		font-size: var(--text-xs);
		color: var(--ink-2);
		padding: 0;
		margin-bottom: 6px;
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.chip {
		position: relative;
		display: inline-flex;
		align-items: center;
		padding: 4px 10px;
		font-size: var(--text-sm);
		color: var(--ink-2);
		background: var(--bg-inset);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		cursor: pointer;
	}
	.chip input {
		position: absolute;
		inset: 0;
		opacity: 0;
		margin: 0;
		cursor: pointer;
	}
	.chip:hover {
		border-color: var(--ink-2);
	}
	.chip.on {
		color: var(--ink);
		border-color: var(--accent);
		background: var(--bg-panel);
	}
	.chip:has(input:focus-visible) {
		outline: 2px solid var(--accent);
		outline-offset: 1px;
	}
	.request {
		margin: 0;
		padding: 10px 12px;
		display: flex;
		flex-direction: column;
		gap: 4px;
		font-size: var(--text-xs);
	}
	.request div {
		display: grid;
		grid-template-columns: 11ch 1fr;
		gap: 8px;
	}
	.request dt {
		color: var(--ink-2);
	}
	.request dd {
		margin: 0;
		overflow-wrap: anywhere;
	}
	.result {
		padding: 12px;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.score-row {
		display: flex;
		align-items: baseline;
		gap: 10px;
	}
	.score-row .label {
		margin: 0;
		flex: 1;
	}
	.score-n {
		font-size: var(--text-lg);
		font-weight: 600;
		line-height: 1;
	}
	.band {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.meter {
		position: relative;
		height: 6px;
		background: var(--bg-inset);
		border: 1px solid var(--border);
		border-radius: var(--radius);
		overflow: hidden;
	}
	.meter-fill {
		display: block;
		height: 100%;
		background: var(--accent);
		transition: width 0.4s ease;
	}
	.tick {
		position: absolute;
		top: 0;
		bottom: 0;
		width: 1px;
		background: var(--rule);
	}
	.kv {
		display: flex;
		align-items: center;
		gap: 8px;
		font-size: var(--text-sm);
	}
	.kv .label {
		margin: 0;
		min-width: 9ch;
	}
	.policy {
		font-size: var(--text-xs);
	}
	.mode {
		display: flex;
		align-items: center;
		gap: 0;
		flex-wrap: wrap;
	}
	.mode legend {
		float: left;
		min-width: 9ch;
		margin: 0;
	}
	.opt {
		position: relative;
		padding: 2px 10px;
		font-size: var(--text-xs);
		font-family: var(--font-mono);
		color: var(--ink-2);
		background: var(--bg-inset);
		border: 1px solid var(--border);
		cursor: pointer;
	}
	.opt:first-of-type {
		border-radius: var(--radius) 0 0 var(--radius);
	}
	.opt:last-of-type {
		border-radius: 0 var(--radius) var(--radius) 0;
		border-left: none;
	}
	.opt input {
		position: absolute;
		inset: 0;
		opacity: 0;
		margin: 0;
		cursor: pointer;
	}
	.opt.on {
		background: var(--accent);
		border-color: var(--accent);
		color: var(--on-accent);
	}
	.opt:has(input:focus-visible) {
		outline: 2px solid var(--accent);
		outline-offset: 1px;
	}
	.verdict {
		display: flex;
		align-items: center;
		gap: 10px;
		flex-wrap: wrap;
		padding-top: 10px;
		border-top: 1px solid var(--border);
		font-size: var(--text-sm);
	}
	.status {
		font-size: var(--text-xs);
		color: var(--ink-2);
	}
	.reason {
		width: 100%;
		margin: 0;
	}
	.note {
		margin: 0;
	}
	@media (prefers-reduced-motion: reduce) {
		.meter-fill,
		.layer {
			transition: none;
		}
	}
</style>
