/**
 * Pure layout maths for the tour overlay: the spotlight rectangle around one
 * or more target elements and where the coach-mark card goes. Kept free of
 * the DOM so the placement rules are unit-tested.
 */

export interface Rect {
	top: number;
	left: number;
	width: number;
	height: number;
}

export interface Size {
	width: number;
	height: number;
}

export type Placement = 'top' | 'right' | 'bottom' | 'left';

/** The smallest rectangle containing every rect (a step may spotlight several tiles). */
export function unionRect(rects: Rect[]): Rect {
	if (rects.length === 0) return { top: 0, left: 0, width: 0, height: 0 };
	let top = Infinity;
	let left = Infinity;
	let right = -Infinity;
	let bottom = -Infinity;
	for (const r of rects) {
		top = Math.min(top, r.top);
		left = Math.min(left, r.left);
		right = Math.max(right, r.left + r.width);
		bottom = Math.max(bottom, r.top + r.height);
	}
	return { top, left, width: right - left, height: bottom - top };
}

export function padRect(r: Rect, pad: number): Rect {
	return {
		top: r.top - pad,
		left: r.left - pad,
		width: r.width + 2 * pad,
		height: r.height + 2 * pad
	};
}

export function lerpRect(a: Rect, b: Rect, t: number): Rect {
	const mix = (x: number, y: number) => x + (y - x) * t;
	return {
		top: mix(a.top, b.top),
		left: mix(a.left, b.left),
		width: mix(a.width, b.width),
		height: mix(a.height, b.height)
	};
}

export function easeInOut(t: number): number {
	return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

/** True when `r` lies fully inside the viewport, `margin` away from its edges. */
export function fits(r: Rect, viewport: Size, margin: number): boolean {
	return (
		r.top >= margin &&
		r.left >= margin &&
		r.top + r.height <= viewport.height - margin &&
		r.left + r.width <= viewport.width - margin
	);
}

function clamp(n: number, lo: number, hi: number): number {
	return Math.max(lo, Math.min(hi, n));
}

const OPPOSITE: Record<Placement, Placement> = {
	top: 'bottom',
	bottom: 'top',
	left: 'right',
	right: 'left'
};

function candidate(target: Rect, card: Size, placement: Placement, gap: number): Rect {
	switch (placement) {
		case 'right':
			return { top: target.top, left: target.left + target.width + gap, ...card };
		case 'left':
			return { top: target.top, left: target.left - gap - card.width, ...card };
		case 'bottom':
			return { top: target.top + target.height + gap, left: target.left, ...card };
		case 'top':
			return { top: target.top - gap - card.height, left: target.left, ...card };
	}
}

/**
 * Where the card goes: the preferred side when the card fits there, else the
 * opposite side, else the remaining two; the result is always clamped into
 * the viewport so the card never leaves the screen even when nothing fits.
 */
export function placeCard(
	target: Rect,
	card: Size,
	viewport: Size,
	preferred: Placement,
	gap = 12,
	margin = 16
): Rect & { placement: Placement } {
	const order: Placement[] = [
		preferred,
		OPPOSITE[preferred],
		...(['right', 'bottom', 'left', 'top'] as Placement[]).filter(
			(p) => p !== preferred && p !== OPPOSITE[preferred]
		)
	];
	let chosen: Placement = preferred;
	let rect = candidate(target, card, preferred, gap);
	for (const p of order) {
		const c = candidate(target, card, p, gap);
		if (fits(c, viewport, margin)) {
			chosen = p;
			rect = c;
			break;
		}
	}
	return {
		placement: chosen,
		width: card.width,
		height: card.height,
		top: clamp(rect.top, margin, Math.max(margin, viewport.height - margin - card.height)),
		left: clamp(rect.left, margin, Math.max(margin, viewport.width - margin - card.width))
	};
}

/** A card with no target sits in the middle of the viewport. */
export function centreCard(card: Size, viewport: Size): Rect {
	return {
		top: Math.max(16, (viewport.height - card.height) / 2),
		left: Math.max(16, (viewport.width - card.width) / 2),
		...card
	};
}
