/**
 * Modal focus handling for dialogs and drawers: moves focus inside on mount,
 * keeps Tab / Shift+Tab inside, and hands focus back to whatever had it
 * before (the opener) on destroy. Escape is left to the component.
 */

const FOCUSABLE =
	'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"]), summary';

export function focusables(root: HTMLElement): HTMLElement[] {
	return [...root.querySelectorAll<HTMLElement>(FOCUSABLE)].filter(
		(el) => !el.hasAttribute('inert') && el.getClientRects().length > 0
	);
}

export function focusTrap(node: HTMLElement, opts: { initial?: string } = {}) {
	const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;

	queueMicrotask(() => {
		const first =
			(opts.initial && node.querySelector<HTMLElement>(opts.initial)) ||
			node.querySelector<HTMLElement>('[autofocus]') ||
			focusables(node)[0];
		if (first) first.focus();
		else {
			if (!node.hasAttribute('tabindex')) node.setAttribute('tabindex', '-1');
			node.focus();
		}
	});

	function onkeydown(e: KeyboardEvent) {
		if (e.key !== 'Tab') return;
		const items = focusables(node);
		if (items.length === 0) {
			e.preventDefault();
			return;
		}
		const first = items[0];
		const last = items[items.length - 1];
		const active = document.activeElement;
		if (e.shiftKey && (active === first || !node.contains(active))) {
			e.preventDefault();
			last.focus();
		} else if (!e.shiftKey && (active === last || !node.contains(active))) {
			e.preventDefault();
			first.focus();
		}
	}

	node.addEventListener('keydown', onkeydown);
	return {
		destroy() {
			node.removeEventListener('keydown', onkeydown);
			if (opener && opener.isConnected) opener.focus();
		}
	};
}
