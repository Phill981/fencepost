/**
 * Keyboard model for a WAI-ARIA tablist with automatic activation: Left/Right
 * move and select, Home/End jump. Tabs are expected at `#${prefix}-${id}`.
 */
export function tabKeydown<T extends string>(
	e: KeyboardEvent,
	ids: readonly T[],
	current: T,
	select: (id: T) => void,
	prefix = 'tab'
) {
	const i = ids.indexOf(current);
	let next: number | null = null;
	if (e.key === 'ArrowRight') next = (i + 1) % ids.length;
	else if (e.key === 'ArrowLeft') next = (i - 1 + ids.length) % ids.length;
	else if (e.key === 'Home') next = 0;
	else if (e.key === 'End') next = ids.length - 1;
	if (next === null) return;
	e.preventDefault();
	select(ids[next]);
	document.getElementById(`${prefix}-${ids[next]}`)?.focus();
}
