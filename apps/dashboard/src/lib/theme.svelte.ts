/**
 * Theme choice: 'system' follows the OS, 'light' / 'dark' force a scheme.
 *
 * Applied as data-theme on <html> (system = no attribute); tokens.css does the
 * rest. The same storage key is read by the pre-paint script in app.html, so
 * the first frame is already in the right scheme. Every storage access is
 * guarded — private windows and blocked site data must still render.
 */

import { labelMap } from '$lib/i18n/translate';

export type ThemeChoice = 'system' | 'light' | 'dark';

export const THEME_KEY = 'fencepost-theme';
export const THEME_ORDER: ThemeChoice[] = ['system', 'light', 'dark'];

/** Fired on window whenever the applied theme changes (canvas code re-reads tokens). */
export const THEME_EVENT = 'fencepost:themechange';

function isChoice(v: unknown): v is ThemeChoice {
	return v === 'system' || v === 'light' || v === 'dark';
}

function readStored(): ThemeChoice {
	try {
		const v = typeof localStorage !== 'undefined' ? localStorage.getItem(THEME_KEY) : null;
		return isChoice(v) ? v : 'system';
	} catch {
		return 'system';
	}
}

function writeStored(choice: ThemeChoice) {
	try {
		if (choice === 'system') localStorage.removeItem(THEME_KEY);
		else localStorage.setItem(THEME_KEY, choice);
	} catch {
		/* storage unavailable: the choice lasts for this page view only */
	}
}

function apply(choice: ThemeChoice) {
	if (typeof document === 'undefined') return;
	const root = document.documentElement;
	if (choice === 'system') root.removeAttribute('data-theme');
	else root.setAttribute('data-theme', choice);
	window.dispatchEvent(new CustomEvent(THEME_EVENT, { detail: choice }));
}

export const theme = $state<{ choice: ThemeChoice }>({ choice: readStored() });

export function setTheme(choice: ThemeChoice) {
	theme.choice = choice;
	writeStored(choice);
	apply(choice);
}

/** system → light → dark → system */
export function cycleTheme() {
	const i = THEME_ORDER.indexOf(theme.choice);
	setTheme(THEME_ORDER[(i + 1) % THEME_ORDER.length]);
}

export const THEME_LABEL = labelMap<ThemeChoice>({
	system: 'theme.system',
	light: 'theme.light',
	dark: 'theme.dark'
});

export const THEME_NAME = labelMap<ThemeChoice>({
	system: 'theme.nameSystem',
	light: 'theme.nameLight',
	dark: 'theme.nameDark'
});

/** Subscribe to any change of the effective scheme (toggle or OS switch). */
export function onSchemeChange(fn: () => void): () => void {
	if (typeof window === 'undefined') return () => {};
	const mq = window.matchMedia('(prefers-color-scheme: dark)');
	window.addEventListener(THEME_EVENT, fn);
	mq.addEventListener('change', fn);
	return () => {
		window.removeEventListener(THEME_EVENT, fn);
		mq.removeEventListener('change', fn);
	};
}
