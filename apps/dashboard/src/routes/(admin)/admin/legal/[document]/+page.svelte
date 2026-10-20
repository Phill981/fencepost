<script lang="ts">
	import { page } from '$app/state';
	import {
		AdminError,
		admin,
		type LegalDetail,
		type LegalSlug,
		type Locale2
	} from '$lib/admin/api';
	import { diffLines, diffStats, docLines } from '$lib/admin/format';
	import {
		BLOCK_TYPES,
		blockText,
		cloneDoc,
		sameDoc,
		slugId,
		textBlock,
		type BlockType
	} from '$lib/admin/legalEdit';
	import { load } from '$lib/admin/state.svelte';
	import { legalPage } from '$lib/legal';
	import LegalPage from '$lib/legal/LegalPage.svelte';
	import { fillCompany, mergeCompany, withDocs } from '$lib/legal/live';
	import type { LegalDoc } from '$lib/legal/types';
	import { t, type MessageKey } from '$lib/i18n';
	import { fmtDateTime } from '$lib/utils/format';

	const slug = (page.params.document ?? 'privacy') as LegalSlug;
	const NAME: Record<string, MessageKey> = {
		imprint: 'admin.docImprint',
		terms: 'admin.docTerms',
		privacy: 'admin.docPrivacy'
	};
	const BLOCK_LABEL: Record<BlockType, MessageKey> = {
		p: 'admin.blockP',
		list: 'admin.blockList',
		rows: 'admin.blockRows',
		note: 'admin.blockNote'
	};
	const LOCALES: Locale2[] = ['de', 'en'];

	let detail = $state<LegalDetail | null>(null);
	let loadError = $state('');
	let locale: Locale2 = $state('de');
	let work: Record<Locale2, LegalDoc | null> = $state({ de: null, en: null });
	let saved: Record<Locale2, LegalDoc | null> = $state({ de: null, en: null });
	let view: 'preview' | 'diff' = $state('preview');
	let busy = $state(false);
	let message = $state('');
	let error = $state('');

	async function fetchDetail() {
		try {
			const d = await load(admin.legalDoc(slug));
			detail = d;
			for (const l of LOCALES) {
				const src = d.drafts[l]?.body ?? d.published[l]?.body ?? null;
				work[l] = src ? cloneDoc(src) : null;
				saved[l] = src ? cloneDoc(src) : null;
			}
		} catch (e) {
			loadError = e instanceof Error ? e.message : String(e);
		}
	}
	void fetchDetail();

	const doc = $derived(work[locale]);
	const published = $derived(detail?.published[locale]?.body ?? null);
	const dirty = $derived(LOCALES.some((l) => !sameDoc(work[l], saved[l])));
	const hasDraft = $derived(
		!!detail && LOCALES.some((l) => detail!.drafts[l] !== null || !sameDoc(work[l], published))
	);
	const company = $derived(mergeCompany(detail?.company));
	const previewContent = $derived(
		doc ? withDocs(legalPage(slug), { [locale]: fillCompany(doc, company) }) : null
	);
	const diff = $derived(diffLines(docLines(published), docLines(doc)));
	const stats = $derived(diffStats(diff));

	function edit(fn: (d: LegalDoc) => void) {
		const d = work[locale];
		if (!d) return;
		fn(d);
		work[locale] = d;
	}
	function addSection(i: number) {
		edit((d) =>
			d.sections.splice(i + 1, 0, {
				id: slugId(
					t('admin.newSection'),
					d.sections.map((s) => s.id)
				),
				heading: t('admin.newSection'),
				blocks: [{ type: 'p', text: '' }]
			})
		);
	}
	function move<T>(arr: T[], i: number, by: number) {
		const j = i + by;
		if (j < 0 || j >= arr.length) return;
		[arr[i], arr[j]] = [arr[j], arr[i]];
	}

	async function saveDrafts() {
		busy = true;
		error = '';
		message = '';
		try {
			for (const l of LOCALES) {
				const w = work[l];
				if (w && !sameDoc(w, saved[l])) {
					await load(admin.saveDraft(slug, l, w));
					saved[l] = cloneDoc(w);
				}
			}
			message = t('admin.draftSaved');
			const d = await admin.legalDoc(slug);
			detail = d;
		} catch (e) {
			error = e instanceof AdminError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}

	async function discard() {
		busy = true;
		error = '';
		try {
			for (const l of LOCALES) if (detail?.drafts[l]) await load(admin.discardDraft(slug, l));
			message = t('admin.draftDiscarded');
			await fetchDetail();
		} catch (e) {
			error = e instanceof AdminError ? e.message : String(e);
		} finally {
			busy = false;
		}
	}

	/* --- publish ----------------------------------------------------------------------- */
	let summaryDe = $state('');
	let summaryEn = $state('');
	let material = $state(false);
	let effective = $state(new Date().toISOString().slice(0, 10));
	let audience: 'all' | 'owners' | 'none' = $state('all');
	let published_msg = $state('');

	async function publish(e: SubmitEvent) {
		e.preventDefault();
		if (dirty) await saveDrafts();
		if (error) return;
		busy = true;
		error = '';
		published_msg = '';
		try {
			const res = await load(
				admin.publish(slug, {
					summary: { de: summaryDe, en: summaryEn },
					material_change: material,
					effective_at: effective ? `${effective}T00:00:00Z` : null,
					audience: material && detail?.broadcastable && audience !== 'none' ? audience : null
				})
			);
			published_msg = res.broadcast
				? t('admin.publishedWithBroadcast', {
						version: res.version,
						n: String(res.broadcast.total)
					})
				: t('admin.publishedVersion', { version: res.version });
			lastBroadcast = res.broadcast?.id ?? null;
			summaryDe = summaryEn = '';
			material = false;
			await fetchDetail();
		} catch (err) {
			error = err instanceof AdminError ? err.message : String(err);
		} finally {
			busy = false;
		}
	}
	let lastBroadcast: string | null = $state(null);

	function noteLang(summary: Partial<Record<Locale2, string | null>>): Locale2 {
		return summary[locale] ? locale : summary.de ? 'de' : 'en';
	}
</script>

<svelte:head
	><title>{t(NAME[slug] ?? 'admin.navDocuments')} — {t('admin.title')}</title></svelte:head
>

<div class="head-row">
	<div>
		<p class="note-line"><a href="/admin/legal">{t('admin.navDocuments')}</a></p>
		<h1 class="page-title">{t(NAME[slug] ?? 'admin.navDocuments')}</h1>
	</div>
	<div class="actions">
		<div class="tabs" role="group" aria-label={t('admin.language')}>
			{#each LOCALES as l (l)}
				<button
					type="button"
					class="tab"
					class:active={locale === l}
					aria-pressed={locale === l}
					onclick={() => (locale = l)}>{l.toUpperCase()}</button
				>
			{/each}
		</div>
		<button type="button" class="btn" disabled={busy || !dirty} onclick={saveDrafts}
			>{t('admin.saveDraft')}</button
		>
		<button
			type="button"
			class="btn btn-ghost"
			disabled={busy || !detail || !LOCALES.some((l) => detail?.drafts[l])}
			onclick={discard}>{t('admin.discardDraft')}</button
		>
	</div>
</div>
{#if message}<p class="note-line" role="status">{message}</p>{/if}
{#if error}<p role="alert" class="err">{error}</p>{/if}
{#if loadError}<p role="alert">{loadError}</p>{/if}

{#if detail && doc}
	<p class="note-line">
		{t('admin.editingBase', {
			version: detail.published[locale]?.version ?? '—'
		})}
		{#if detail.drafts[locale]}· {t('admin.draftFrom', {
				at: fmtDateTime(detail.drafts[locale]!.updated_at ?? '')
			})}{/if}
		· {t('admin.placeholderHint')}
	</p>
	<div class="editor-grid">
		<section class="panel section editor" aria-label={t('admin.editor')}>
			<label class="field">
				<span>{t('admin.docTitle')}</span>
				<input
					class="input"
					value={doc.title}
					oninput={(e) => edit((d) => (d.title = e.currentTarget.value))}
				/>
			</label>
			<label class="field">
				<span>{t('admin.docLead')}</span>
				<textarea
					class="input"
					rows="4"
					value={doc.lead}
					oninput={(e) => edit((d) => (d.lead = e.currentTarget.value))}
				></textarea>
			</label>
			{#each doc.sections as section, si (si)}
				<fieldset class="sec">
					<legend>{t('admin.sectionN', { n: String(si + 1) })}</legend>
					<div class="row2">
						<label class="field grow">
							<span>{t('admin.heading')}</span>
							<input
								class="input"
								value={section.heading}
								oninput={(e) => edit((d) => (d.sections[si].heading = e.currentTarget.value))}
							/>
						</label>
						<label class="field">
							<span>{t('admin.anchor')}</span>
							<input
								class="input mono"
								value={section.id}
								oninput={(e) => edit((d) => (d.sections[si].id = e.currentTarget.value))}
							/>
						</label>
					</div>
					{#each section.blocks as block, bi (bi)}
						<div class="blk">
							<select
								class="input type"
								aria-label={t('admin.blockType')}
								value={block.type}
								onchange={(e) =>
									edit(
										(d) =>
											(d.sections[si].blocks[bi] = textBlock(
												e.currentTarget.value as BlockType,
												blockText(block)
											))
									)}
							>
								{#each BLOCK_TYPES as bt (bt)}<option value={bt}>{t(BLOCK_LABEL[bt])}</option
									>{/each}
							</select>
							<textarea
								class="input"
								rows={Math.min(10, Math.max(2, blockText(block).split('\n').length + 1))}
								aria-label={t(BLOCK_LABEL[block.type])}
								value={blockText(block)}
								onchange={(e) =>
									edit(
										(d) =>
											(d.sections[si].blocks[bi] = textBlock(block.type, e.currentTarget.value))
									)}
							></textarea>
							<div class="blk-tools">
								<button
									type="button"
									class="btn btn-sm btn-ghost"
									aria-label={t('admin.moveUp')}
									onclick={() => edit((d) => move(d.sections[si].blocks, bi, -1))}>↑</button
								>
								<button
									type="button"
									class="btn btn-sm btn-ghost"
									aria-label={t('admin.moveDown')}
									onclick={() => edit((d) => move(d.sections[si].blocks, bi, 1))}>↓</button
								>
								<button
									type="button"
									class="btn btn-sm btn-ghost"
									aria-label={t('admin.removeBlock')}
									onclick={() => edit((d) => d.sections[si].blocks.splice(bi, 1))}>×</button
								>
							</div>
						</div>
					{/each}
					<div class="sec-tools">
						<button
							type="button"
							class="btn btn-sm"
							onclick={() => edit((d) => d.sections[si].blocks.push({ type: 'p', text: '' }))}
							>{t('admin.addBlock')}</button
						>
						<button type="button" class="btn btn-sm" onclick={() => addSection(si)}
							>{t('admin.addSection')}</button
						>
						<button
							type="button"
							class="btn btn-sm btn-ghost"
							onclick={() => edit((d) => move(d.sections, si, -1))}>{t('admin.moveUp')}</button
						>
						<button
							type="button"
							class="btn btn-sm btn-ghost"
							onclick={() => edit((d) => move(d.sections, si, 1))}>{t('admin.moveDown')}</button
						>
						<button
							type="button"
							class="btn btn-sm btn-danger"
							disabled={doc.sections.length <= 1}
							onclick={() => edit((d) => d.sections.splice(si, 1))}
							>{t('admin.removeSection')}</button
						>
					</div>
				</fieldset>
			{/each}
		</section>

		<section class="panel section side">
			<div class="tabs" role="group" aria-label={t('admin.view')}>
				<button
					type="button"
					class="tab"
					class:active={view === 'preview'}
					aria-pressed={view === 'preview'}
					onclick={() => (view = 'preview')}>{t('admin.preview')}</button
				>
				<button
					type="button"
					class="tab"
					class:active={view === 'diff'}
					aria-pressed={view === 'diff'}
					onclick={() => (view = 'diff')}
					>{t('admin.diff', { added: String(stats.added), removed: String(stats.removed) })}</button
				>
			</div>
			{#if view === 'preview' && previewContent}
				<div class="preview-frame">
					<LegalPage content={previewContent} preview previewLang={locale} />
				</div>
			{:else}
				<p class="note-line">
					{t('admin.diffAgainst', { version: detail.published[locale]?.version ?? '—' })}
				</p>
				<div class="diff" role="region" aria-label={t('admin.diffLabel')}>
					{#each diff as d, i (i)}
						<span class={d.op}
							><span class="sr-only"
								>{d.op === 'add'
									? t('admin.added')
									: d.op === 'del'
										? t('admin.removed')
										: ''}</span
							><span aria-hidden="true">{d.op === 'add' ? '+ ' : d.op === 'del' ? '− ' : '  '}</span
							>{d.text}</span
						>
					{/each}
				</div>
			{/if}
		</section>
	</div>

	<section class="panel section">
		<h2>{t('admin.publishTitle')}</h2>
		<form class="publish" onsubmit={publish}>
			<div class="grid-2">
				<label class="field">
					<span>{t('admin.summaryDe')}</span>
					<textarea class="input" rows="3" bind:value={summaryDe}></textarea>
				</label>
				<label class="field">
					<span>{t('admin.summaryEn')}</span>
					<textarea class="input" rows="3" bind:value={summaryEn}></textarea>
				</label>
			</div>
			<div class="row2">
				<label class="field">
					<span>{t('admin.effectiveDate')}</span>
					<input class="input" type="date" bind:value={effective} required />
				</label>
				<label class="check">
					<input type="checkbox" bind:checked={material} />
					{t('admin.materialChange')}
				</label>
			</div>
			<p class="note-line">{t('admin.materialHelp')}</p>
			{#if material && detail.broadcastable}
				<fieldset class="audience">
					<legend>{t('admin.notify')}</legend>
					<label class="check"
						><input type="radio" bind:group={audience} value="all" />
						{t('admin.audienceAll')}</label
					>
					<label class="check"
						><input type="radio" bind:group={audience} value="owners" />
						{t('admin.audienceOwners')}</label
					>
					<label class="check"
						><input type="radio" bind:group={audience} value="none" />
						{t('admin.audienceNone')}</label
					>
					<p class="note-line">{t('admin.broadcastHelp')}</p>
				</fieldset>
			{/if}
			<div>
				<button
					type="submit"
					class="btn btn-primary"
					disabled={busy || !hasDraft || !(summaryDe.trim() || summaryEn.trim())}
					>{t('admin.publish')}</button
				>
				{#if !hasDraft}<span class="note-line">{t('admin.nothingToPublish')}</span>{/if}
			</div>
			{#if published_msg}
				<p role="status">
					{published_msg}
					{#if lastBroadcast}<a href={`/admin/broadcasts/${lastBroadcast}`}
							>{t('admin.viewBroadcast')}</a
						>{/if}
				</p>
			{/if}
		</form>
	</section>

	<section class="panel section">
		<h2>{t('admin.history')}</h2>
		<table class="data">
			<thead>
				<tr>
					<th scope="col">{t('admin.version')}</th>
					<th scope="col">{t('admin.published')}</th>
					<th scope="col">{t('admin.effectiveDate')}</th>
					<th scope="col">{t('admin.summary')}</th>
				</tr>
			</thead>
			<tbody>
				{#each detail.history as h (h.version)}
					<tr>
						<td class="mono"
							>{h.version}{#if h.material_change}
								<span class="badge badge-warn">{t('admin.material')}</span>{/if}</td
						>
						<td>{h.published_at ? fmtDateTime(h.published_at) : '—'}</td>
						<td>{h.effective_at ? fmtDateTime(h.effective_at) : '—'}</td>
						<!-- The change note is the document's own text, in the language it was written in. -->
						<td lang={noteLang(h.summary)}>{h.summary[noteLang(h.summary)] ?? ''}</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</section>
{/if}

<style>
	.editor-grid {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
		gap: 20px;
		align-items: start;
	}
	.editor {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.side {
		position: sticky;
		top: calc(var(--header-h) + 16px);
		max-height: calc(100vh - var(--header-h) - 32px);
		overflow: auto;
	}
	.preview-frame {
		margin-top: 12px;
		border: 1px solid var(--border);
		border-radius: var(--radius);
		background: var(--bg);
	}
	.sec {
		border: 1px solid var(--border);
		border-radius: var(--radius);
		padding: 12px;
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	.sec legend {
		font-size: var(--text-sm);
		font-weight: 600;
		padding: 0 6px;
	}
	.row2 {
		display: flex;
		gap: 12px;
		align-items: flex-end;
	}
	.grow {
		flex: 1;
	}
	.blk {
		display: grid;
		grid-template-columns: 140px 1fr auto;
		gap: 8px;
		align-items: start;
	}
	.blk-tools,
	.sec-tools {
		display: flex;
		gap: 4px;
		flex-wrap: wrap;
	}
	.diff {
		margin-top: 8px;
		font-size: var(--text-xs);
		line-height: 1.6;
		font-family: var(--font-mono, monospace);
		word-break: break-word;
		background: var(--bg-panel);
		border-radius: var(--radius);
		padding: 10px;
	}
	.diff > span {
		white-space: pre-wrap;
	}
	.diff .add {
		background: var(--accent-tint);
		color: var(--accent-text);
		display: block;
	}
	.diff .del {
		background: var(--block-tint, var(--warn-tint));
		color: var(--block-text, var(--warn-text));
		text-decoration: line-through;
		display: block;
	}
	.diff .same {
		display: block;
		color: var(--ink-2);
	}
	.publish {
		display: flex;
		flex-direction: column;
		gap: 12px;
	}
	.check {
		display: flex;
		gap: 8px;
		align-items: center;
		font-size: var(--text-sm);
	}
	.audience {
		border: 1px solid var(--border);
		border-radius: var(--radius);
		padding: 10px 14px;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.err {
		color: var(--block-text, var(--block));
	}
</style>
