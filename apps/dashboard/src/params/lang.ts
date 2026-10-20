import type { ParamMatcher } from '@sveltejs/kit';

// The language prefix of the marketing site: German under /de/…, English unprefixed.
export const match: ParamMatcher = (param) => param === 'de';
