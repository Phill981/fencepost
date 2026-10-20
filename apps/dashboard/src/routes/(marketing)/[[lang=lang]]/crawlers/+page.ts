import { LANG_ENTRIES } from '$lib/marketing/lang';
import type { EntryGenerator } from './$types';

// The bot directory index: static, indexable HTML at build time, English and German (/de).
export const prerender = true;
export const ssr = true;

export const entries: EntryGenerator = () => LANG_ENTRIES;
