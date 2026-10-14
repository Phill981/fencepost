/**
 * Pure layout math shared by the hand-rolled SVG charts, extracted so it can
 * be unit-tested without a DOM.
 */

export interface StackSegment {
	/** index into the input values */
	index: number;
	/** top edge, px from the top of the plot */
	y: number;
	/** rendered height, px (0 when the value is 0) */
	h: number;
}

/**
 * Lay out one stacked bar bottom-up with a fixed surface gap between visible
 * segments. Boundaries stay true to the data (the gap is carved out of each
 * lower segment's top edge, never added to the stack), so the bar's total
 * height still reads the total value.
 *
 * @param values   segment values, bottom-up
 * @param scale    px per unit
 * @param baseline y of the stack's baseline (px from the top of the plot)
 * @param gap      surface gap between adjacent visible segments, px
 */
export function stackSegments(
	values: number[],
	scale: number,
	baseline: number,
	gap = 2
): StackSegment[] {
	const out: StackSegment[] = [];
	let cum = 0;
	for (let i = 0; i < values.length; i++) {
		const v = Math.max(values[i], 0);
		const bottom = baseline - cum * scale;
		cum += v;
		const top = baseline - cum * scale;
		const full = bottom - top;
		if (v === 0) {
			out.push({ index: i, y: top, h: 0 });
			continue;
		}
		const hasVisibleAbove = values.slice(i + 1).some((u) => u > 0);
		// carve the gap from this segment's top; keep at least 1px so tiny
		// segments stay visible (the tooltip and table carry the exact value)
		const h = hasVisibleAbove ? Math.max(full - gap, Math.min(full, 1)) : full;
		out.push({ index: i, y: bottom - h, h });
	}
	return out;
}

export interface TooltipPlacement {
	left: number;
	top: number;
}

/**
 * Place a tooltip near the pointer, flipped and clamped so it always stays
 * inside its container.
 *
 * @param x,y     pointer position, px relative to the container
 * @param w,h     rendered tooltip size, px
 * @param boundsW,boundsH container size, px
 * @param offset  preferred distance from the pointer, px
 */
export function clampTooltip(
	x: number,
	y: number,
	w: number,
	h: number,
	boundsW: number,
	boundsH: number,
	offset = 12
): TooltipPlacement {
	let left = x + offset;
	if (left + w > boundsW) left = x - offset - w;
	left = Math.min(Math.max(left, 0), Math.max(boundsW - w, 0));

	let top = y - h - offset;
	if (top < 0) top = y + offset;
	top = Math.min(Math.max(top, 0), Math.max(boundsH - h, 0));

	return { left, top };
}

/** Nearest index in a list of x positions — crosshair snapping. */
export function nearestIndex(xs: number[], x: number): number {
	if (xs.length === 0) return -1;
	let best = 0;
	let bestD = Math.abs(xs[0] - x);
	for (let i = 1; i < xs.length; i++) {
		const d = Math.abs(xs[i] - x);
		if (d < bestD) {
			best = i;
			bestD = d;
		}
	}
	return best;
}

/** A clean max for a y axis: 1-2-5 progression covering `max`. */
export function niceMax(max: number): number {
	if (max <= 0) return 1;
	const exp = Math.floor(Math.log10(max));
	const base = Math.pow(10, exp);
	for (const m of [1, 2, 5, 10]) {
		if (m * base >= max) return m * base;
	}
	return 10 * base;
}
