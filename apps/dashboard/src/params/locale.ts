import type { ParamMatcher } from '@sveltejs/kit';
import { isLocale } from '$lib/i18n/locale.svelte';

// A full locale segment (`en`, `de`), for URLs that name every language.
export const match: ParamMatcher = (param) => isLocale(param);
