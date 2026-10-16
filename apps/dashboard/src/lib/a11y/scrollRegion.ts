/**
 * Makes an overflow container keyboard-scrollable only while it actually
 * overflows (WCAG 2.1.1 / axe "scrollable-region-focusable"): tabindex="0"
 * when the content is wider or taller than the box, no extra tab stop when
 * it fits.
 */
export function scrollRegion(node: HTMLElement) {
	const sync = () => {
		const overflows =
			node.scrollWidth > node.clientWidth + 1 || node.scrollHeight > node.clientHeight + 1;
		if (overflows) node.setAttribute('tabindex', '0');
		else node.removeAttribute('tabindex');
	};
	const ro = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(sync);
	ro?.observe(node);
	const mo = new MutationObserver(sync);
	mo.observe(node, { childList: true, subtree: true });
	sync();
	return {
		destroy() {
			ro?.disconnect();
			mo.disconnect();
		}
	};
}
