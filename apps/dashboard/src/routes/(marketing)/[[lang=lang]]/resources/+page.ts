import { LANG_ENTRIES } from '$lib/marketing/lang';
import type { EntryGenerator } from './$types';

// The guides index: static, indexable HTML at build time, English and German (/de).
export const prerender = true;
export const ssr = true;

export const entries: EntryGenerator = () => LANG_ENTRIES;
