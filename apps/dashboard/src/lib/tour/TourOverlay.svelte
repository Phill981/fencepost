<script lang="ts">
	import { siteLink } from '$lib/marketing/lang';
	/*
	 * The tour overlay: a scrim with a spotlight cut out around the step's
	 * target (SVG mask), a coach-mark card next to it, and the keyboard /
	 * screen-reader plumbing. Mounted once by the (app) layout; it navigates
	 * between pages itself and waits for a step's target, which arrives with
	 * the page's data. The travel between two spotlights is a small
	 * requestAnimationFrame tween (no animation library); reduced motion
	 * jumps instead.
	 */
	import { afterNavigate, goto } from '$app/navigation';
	import { tick } from 'svelte';
	import { focusTrap } from '$lib/a11y/focusTrap';
	import { t } from '$lib/i18n';
	import {
		centreCard,
		easeInOut,
		lerpRect,
		padRect,
		placeCard,
		unionRect,
		type Rect
	} from './geometry';
	import { TOUR_STEPS } from './steps';
	import { endTour, goToStep, tour } from './tour.svelte';

	const PAD = 6;
	const TRAVEL_MS = 380;
	/** How long a step waits for its target (async data) before it is skipped. */
	const WAIT_MS = 6000;
	const RECHECK_MS = 400;

	const total = TOUR_STEPS.length;
	const step = $derived(TOUR_STEPS[tour.index]);
	const last = $derived(tour.index === total - 1);

	let cardEl: HTMLDivElement | undefined = $state();
	let nextBtn: HTMLButtonElement | undefined = $state();
	let hole: Rect | null = $state(null);
	let card = $state({ top: 0, left: 0 });
	let placement = $state('bottom');
	/** The card is positioned and may be shown (and focused). */
	let visible = $state(false);
	let announce = $state('');

	let targets: Element[] = [];
	/* Bumped by every show() so an older run (slow page, skipped step) stops. */
	let token = 0;
	let direction: 1 | -1 = 1;
	let cancelTween: (() => void) | null = null;
	let observer: ResizeObserver | null = null;
	let recheck: ReturnType<typeof setInterval> | undefined;

	function reducedMotion(): boolean {
		return (
			typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches
		);
	}

	function rectOf(el: Element): Rect {
		const r = el.getBoundingClientRect();
		return { top: r.top, left: r.left, width: r.width, height: r.height };
	}

	function visibleEls(selector: string): Element[] {
		return [...document.querySelectorAll(selector)].filter((el) => el.getClientRects().length > 0);
	}

	async function waitFor(selector: string, my: number): Promise<Element[]> {
		const until = performance.now() + WAIT_MS;
		while (performance.now() < until && my === token) {
			const els = visibleEls(selector);
			if (els.length > 0) return els;
			await new Promise((r) => setTimeout(r, 100));
		}
		return [];
	}

	function measure(): { hole: Rect | null; card: { top: number; left: number } } {
		const viewport = { width: window.innerWidth, height: window.innerHeight };
		const size = { width: cardEl?.offsetWidth ?? 320, height: cardEl?.offsetHeight ?? 200 };
		if (!step.target || targets.length === 0) {
			placement = 'centre';
			return { hole: null, card: centreCard(size, viewport) };
		}
		const h = padRect(unionRect(targets.map(rectOf)), PAD);
		const c = placeCard(h, size, viewport, step.placement);
		placement = c.placement;
		return { hole: h, card: { top: c.top, left: c.left } };
	}

	function apply(to: ReturnType<typeof measure>) {
		hole = to.hole;
		card = to.card;
	}

	/** Move spotlight and card from where they are to `to`. */
	function travel(to: ReturnType<typeof measure>) {
		cancelTween?.();
		cancelTween = null;
		const fromHole = hole;
		const fromCard = { ...card, width: 0, height: 0 };
		if (reducedMotion() || !visible || !fromHole || !to.hole) {
			apply(to);
			return;
		}
		const toHole = to.hole;
		const toCard = { ...to.card, width: 0, height: 0 };
		const start = performance.now();
		let raf = 0;
		const frame = (now: number) => {
			const p = Math.min(1, (now - start) / TRAVEL_MS);
			const e = easeInOut(p);
			hole = lerpRect(fromHole, toHole, e);
			const c = lerpRect(fromCard, toCard, e);
			card = { top: c.top, left: c.left };
			if (p < 1) raf = requestAnimationFrame(frame);
			else cancelTween = null;
		};
		raf = requestAnimationFrame(frame);
		cancelTween = () => cancelAnimationFrame(raf);
	}

	/* Layout shifts (data landing, a resize, the user scrolling with the
	   wheel) re-measure at once; a target that left the DOM (page remount)
	   is looked up again. */
	function resync() {
		if (!tour.active || !visible || cancelTween) return;
		apply(measure());
	}

	function watch(els: Element[]) {
		observer?.disconnect();
		observer = new ResizeObserver(resync);
		for (const el of els) observer.observe(el);
		clearInterval(recheck);
		recheck = setInterval(() => {
			if (tour.active && targets.length > 0 && targets.some((el) => !el.isConnected)) show();
		}, RECHECK_MS);
	}

	function skip() {
		const next = tour.index + direction;
		if (next < 0 || next >= total) endTour('done');
		else goToStep(next);
	}

	async function show() {
		const my = ++token;
		const s = TOUR_STEPS[tour.index];
		if (location.pathname !== s.route) {
			visible = false;
			await goto(s.route);
			if (my !== token) return;
		}
		await tick();
		let els: Element[] = [];
		if (s.target) {
			els = await waitFor(s.target, my);
			if (my !== token) return;
			if (els.length === 0) {
				skip();
				return;
			}
			const union = unionRect(els.map(rectOf));
			const tall = union.height > window.innerHeight * 0.5;
			els[0].scrollIntoView({ block: tall ? 'start' : 'center', inline: 'nearest' });
		}
		targets = els;
		watch(els);
		await tick();
		if (my !== token) return;
		travel(measure());
		visible = true;
		announce = t('tour.announce', { n: tour.index + 1, total, title: t(s.title) });
		// Navigation hands focus to the document; the card takes it back.
		await tick();
		if (my !== token) return;
		if (cardEl && !cardEl.contains(document.activeElement)) nextBtn?.focus({ preventScroll: true });
	}

	function stop() {
		token++;
		cancelTween?.();
		cancelTween = null;
		observer?.disconnect();
		observer = null;
		clearInterval(recheck);
		targets = [];
		visible = false;
		hole = null;
		announce = '';
	}

	$effect(() => {
		if (!tour.active) {
			stop();
			return;
		}
		void tour.index;
		show();
	});

	afterNavigate(() => {
		// The user left the step's page by keyboard shortcut: bring the tour along.
		if (tour.active && location.pathname !== TOUR_STEPS[tour.index].route) show();
	});

	function next() {
		direction = 1;
		if (last) endTour('done');
		else goToStep(tour.index + 1);
	}

	function back() {
		direction = -1;
		if (tour.index > 0) goToStep(tour.index - 1);
	}

	function onkeydown(e: KeyboardEvent) {
		if (e.key === 'Escape') {
			e.preventDefault();
			e.stopPropagation();
			endTour('dismissed');
			return;
		}
		const el = e.target as HTMLElement;
		const control = el instanceof HTMLButtonElement || el instanceof HTMLAnchorElement;
		if (e.key === 'Enter' && !control) {
			e.preventDefault();
			next();
		} else if (e.key === 'ArrowRight') {
			e.preventDefault();
			next();
		} else if (e.key === 'ArrowLeft') {
			e.preventDefault();
			back();
		}
	}
</script>

<svelte:window onresize={resync} onscroll={resync} />

{#if tour.active}
	<div class="tour-layer" aria-hidden="true" data-testid="tour-scrim">
		<svg class="tour-scrim" width="100%" height="100%">
			<defs>
				<mask id="tour-mask">
					<rect width="100%" height="100%" fill="#fff" />
					{#if hole}
						<rect
							x={hole.left}
							y={hole.top}
							width={hole.width}
							height={hole.height}
							rx="6"
							fill="#000"
						/>
					{/if}
				</mask>
			</defs>
			<rect class="scrim" width="100%" height="100%" mask="url(#tour-mask)" />
			{#if hole}
				<rect
					class="ring"
					x={hole.left}
					y={hole.top}
					width={hole.width}
					height={hole.height}
					rx="6"
				/>
			{/if}
		</svg>
	</div>
	<div
		class="tour-card"
		role="dialog"
		aria-modal="true"
		aria-label={t('tour.dialog')}
		aria-describedby="tour-body"
		data-testid="tour"
		data-step={step.id}
		data-placement={placement}
		style:top="{card.top}px"
		style:left="{card.left}px"
		class:placed={visible}
		bind:this={cardEl}
		use:focusTrap={{ initial: '[data-tour-next]' }}
		{onkeydown}
	>
		<p class="counter">{t('tour.counter', { n: tour.index + 1, total })}</p>
		<h2 id="tour-title">{t(step.title)}</h2>
		<p id="tour-body">{t(step.body)}</p>
		{#if !step.target}
			<p class="links">
				<a href="/install" onclick={() => endTour('done')}>{t('tour.done.install')}</a>
				<a href={siteLink('/docs/getting-started')} target="_blank" rel="noopener"
					>{t('tour.done.docs')}<span class="sr-only"> {t('auth.opensNewTab')}</span></a
				>
			</p>
		{/if}
		<div class="actions">
			{#if !last}
				<button type="button" class="btn skip" onclick={() => endTour('dismissed')}
					>{t('tour.skip')}</button
				>
			{/if}
			<span class="spacer"></span>
			<button type="button" class="btn" disabled={tour.index === 0} onclick={back}
				>{t('tour.back')}</button
			>
			<button
				type="button"
				class="btn btn-primary"
				data-tour-next
				bind:this={nextBtn}
				onclick={next}>{last ? t('tour.finish') : t('tour.next')}</button
			>
		</div>
		<p class="keys muted" aria-hidden="true">{t('tour.keys')}</p>
	</div>
	<div class="sr-only" role="status" aria-live="polite">{announce}</div>
{/if}

<style>
	.tour-layer {
		position: fixed;
		inset: 0;
		z-index: 80;
	}
	.tour-scrim {
		display: block;
		width: 100%;
		height: 100%;
		pointer-events: none;
	}
	.scrim {
		fill: color-mix(in srgb, var(--ink) 42%, transparent);
	}
	.ring {
		fill: none;
		stroke: var(--accent);
		stroke-width: 2;
		rx: 12;
	}
	/* Measured and placed before it is shown; opacity (not visibility) so the
	   buttons are focusable from the first frame. */
	.tour-card {
		position: fixed;
		z-index: 81;
		width: 320px;
		opacity: 0;
		pointer-events: none;
	}
	.tour-card.placed {
		opacity: 1;
		pointer-events: auto;
	}
	.tour-card {
		padding: 18px 20px 16px;
		background: var(--surface);
		border: 1px solid var(--border);
		border-radius: var(--radius-lg);
		box-shadow:
			inset 0 1px 0 var(--highlight),
			var(--shadow-lg);
		outline: none;
		transition: opacity var(--dur) var(--ease);
	}
	.counter {
		display: inline-flex;
		align-items: center;
		height: 20px;
		padding: 0 8px;
		margin: 0 0 10px;
		font-size: 11px;
		font-weight: 600;
		color: var(--accent-text);
		background: var(--accent-tint);
		border-radius: var(--radius-pill);
	}
	h2 {
		margin: 0 0 6px;
		font-size: var(--text-lg);
		font-weight: 600;
		letter-spacing: -0.015em;
	}
	#tour-body {
		margin: 0;
		font-size: var(--text-sm);
		line-height: 1.55;
		color: var(--ink-2);
	}
	.links {
		display: flex;
		gap: 14px;
		margin: 10px 0 0;
		font-size: var(--text-sm);
	}
	.actions {
		display: flex;
		align-items: center;
		gap: 8px;
		margin-top: 18px;
	}
	.spacer {
		flex: 1;
	}
	.skip {
		border-color: transparent;
		background: none;
		box-shadow: none;
		color: var(--ink-2);
		padding-left: 0;
	}
	.skip:hover {
		transform: none;
		box-shadow: none;
		background: none;
		border-color: transparent;
		color: var(--ink);
	}
	.keys {
		margin: 12px 0 0;
		font-size: var(--text-xs);
	}
</style>
