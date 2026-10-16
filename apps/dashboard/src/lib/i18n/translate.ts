import { catalogue, type MessageKey } from './catalogue';
import { INTL_TAG, i18n, type Locale } from './locale.svelte';
import type { Msg, Params } from './types';

const plurals = new Map<string, Intl.PluralRules>();
const numbers = new Map<string, Intl.NumberFormat>();

function pluralRules(tag: string): Intl.PluralRules {
	let r = plurals.get(tag);
	if (!r) plurals.set(tag, (r = new Intl.PluralRules(tag)));
	return r;
}

function numberFormat(tag: string): Intl.NumberFormat {
	let f = numbers.get(tag);
	if (!f) numbers.set(tag, (f = new Intl.NumberFormat(tag, { maximumFractionDigits: 2 })));
	return f;
}

/** Fill `{name}` placeholders; numbers are formatted for the locale (pass a
 *  string for anything that must not be grouped, such as a year or an id). */
export function interpolate(text: string, params: Params | undefined, tag: string): string {
	if (!params) return text;
	return text.replace(/\{(\w+)\}/g, (m, name: string) => {
		const v = params[name];
		if (v === undefined) return m;
		return typeof v === 'number' ? numberFormat(tag).format(v) : v;
	});
}

export function pick(msg: Msg, params: Params | undefined, tag: string): string {
	if (typeof msg === 'string') return msg;
	const n = Number(params?.count ?? 0);
	if (n === 0 && msg.zero !== undefined) return msg.zero;
	return pluralRules(tag).select(n) === 'one' ? msg.one : msg.other;
}

/** Translate in an explicit locale (tests, `?lang=` previews). */
export function translate(locale: Locale, key: MessageKey, params?: Params): string {
	const tag = INTL_TAG[locale];
	const msg: Msg | undefined = catalogue[locale][key] ?? catalogue.en[key];
	if (msg === undefined) return key;
	return interpolate(pick(msg, params, tag), params, tag);
}

/** Translate in the current locale. Reactive inside components: reading the
 *  locale subscribes the caller, so a language switch re-renders. */
export function t(key: MessageKey, params?: Params): string {
	return translate(i18n.locale, key, params);
}

/** A list whose items follow the locale (index access, length, join, each). */
export function labelList(keys: MessageKey[]): readonly string[] {
	const out: string[] = [];
	keys.forEach((k, i) => Object.defineProperty(out, i, { get: () => t(k), enumerable: true }));
	return out;
}

/** A label map whose values follow the locale: `map[k]` calls t() on access,
 *  so existing `LABELS[x]` lookups stay reactive without changing call sites. */
export function labelMap<K extends string>(
	keys: Record<K, MessageKey>
): Readonly<Record<K, string>> {
	const out = {} as Record<K, string>;
	for (const k of Object.keys(keys) as K[]) {
		Object.defineProperty(out, k, { get: () => t(keys[k]), enumerable: true });
	}
	return out;
}
