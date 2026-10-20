/** Short confirmations ("Saved.") shown by <Toaster />; errors stay inline next to the field. */

export interface ToastItem {
	id: number;
	text: string;
	tone: 'ok' | 'error';
}

const LIFETIME_MS = 4000;
let next = 1;

export const toasts = $state<{ items: ToastItem[] }>({ items: [] });

export function toast(text: string, tone: ToastItem['tone'] = 'ok'): void {
	const id = next++;
	toasts.items = [...toasts.items.slice(-2), { id, text, tone }];
	setTimeout(() => dismiss(id), LIFETIME_MS);
}

export function dismiss(id: number): void {
	toasts.items = toasts.items.filter((t) => t.id !== id);
}
