/**
 * Language leak check: the visible text of a page (plus accessible names,
 * placeholders, titles and alt texts) must not contain an untranslated
 * catalogue key, and must not contain words of the other language.
 *
 * Skipped on purpose: code (`code`, `pre`, `kbd`, `samp`), anything marked
 * with its own different `lang` (the language switch, a bilingual legal
 * note), `[data-i18n-skip]` (user data such as an org or site name the
 * person typed), hidden elements, and words glued to an identifier
 * (`python-requests`, `fp_live_`, `/v1/events`).
 */
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import type { Page } from '@playwright/test';
import { REPO } from './env';

export type Lang = 'en' | 'de';

/** English words that have no business in German text. */
const ENGLISH = [
	'the',
	'and',
	'with',
	'your',
	'you',
	'this',
	'that',
	'from',
	'are',
	'have',
	'has',
	'which',
	'when',
	'been',
	'would',
	'should',
	'their',
	'these',
	'into',
	'about',
	'only',
	'after',
	'before',
	'other',
	'than',
	'every',
	'never',
	'there',
	'what',
	'how',
	'please',
	'click',
	'enter',
	'choose',
	'loading',
	'failed',
	'could',
	'cannot',
	'not',
	'is',
	'of',
	'to',
	'for',
	'by',
	'or',
	'on',
	'it'
];
/** German words that have no business in English text. */
const GERMAN = [
	'der',
	'und',
	'nicht',
	'mit',
	'für',
	'ist',
	'sind',
	'Sie',
	'Ihre',
	'Ihr',
	'wird',
	'werden',
	'eine',
	'einen',
	'einer',
	'auf',
	'über',
	'oder',
	'auch',
	'noch',
	'bei',
	'nach',
	'zum',
	'zur',
	'wenn',
	'kein',
	'keine',
	'wurde',
	'Ihnen',
	'diese',
	'dieser'
];

/** Text that is allowed although it contains a sentinel: names, quotes, data. */
const ALLOW: Record<Lang, RegExp[]> = {
	// German pages quote a few English product and protocol names.
	de: [
		/Web Bot Auth/g,
		/Proof[ -]of[ -]Work/g,
		/Allowed for AI/g,
		/Cloudflare pay per crawl \(no IETF standard yet\)/g,
		/Access denied\./g,
		/A Fencepost site/g,
		/TEST MODE/g
	],
	en: [/Deutsch/g, /Österreich/g]
};

let keys: Set<string> | null = null;

/** Every key of the dashboard catalogue (apps/dashboard/src/lib/i18n/messages). */
export function catalogueKeys(): Set<string> {
	if (keys) return keys;
	const dir = join(REPO, 'apps/dashboard/src/lib/i18n/messages');
	keys = new Set<string>();
	for (const file of readdirSync(dir)) {
		const src = readFileSync(join(dir, file), 'utf8');
		for (const m of src.matchAll(/^\t'([a-z][\w-]*\.[^']+)':/gm)) keys.add(m[1]);
	}
	return keys;
}

/** The page's text in reading order, as lines (one per text node or attribute). */
export async function visibleText(page: Page): Promise<string[]> {
	return page.evaluate(() => {
		const SKIP = 'code, pre, kbd, samp, script, style, noscript, svg title, [data-i18n-skip]';
		const docLang = document.documentElement.lang || 'en';
		const out: string[] = [];
		const ok = (el: Element | null): boolean => {
			if (!el) return false;
			if (el.closest(SKIP)) return false;
			const langEl = el.closest('[lang]');
			if (langEl && langEl !== document.documentElement && langEl.getAttribute('lang') !== docLang)
				return false;
			const h = el as HTMLElement;
			return typeof h.checkVisibility === 'function'
				? h.checkVisibility({ checkOpacity: false, checkVisibilityCSS: true })
				: true;
		};
		const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
		for (let n = walker.nextNode(); n; n = walker.nextNode()) {
			const text = (n.nodeValue ?? '').trim();
			if (text && ok(n.parentElement)) out.push(text);
		}
		for (const el of document.body.querySelectorAll(
			'[aria-label], [placeholder], [title], img[alt]'
		)) {
			if (!ok(el)) continue;
			for (const a of ['aria-label', 'placeholder', 'title', 'alt']) {
				const v = el.getAttribute(a)?.trim();
				if (v) out.push(v);
			}
		}
		return out;
	});
}

export interface Leak {
	kind: 'key' | 'word';
	hit: string;
	text: string;
}

function words(lang: Lang): RegExp {
	const list = lang === 'de' ? ENGLISH : GERMAN;
	// Whole words only; not part of an identifier, a path, a flag or a URL.
	const flags = lang === 'de' ? 'giu' : 'gu';
	return new RegExp(
		`(?<![\\p{L}\\p{N}_./:@#\`'’-])(${list.join('|')})(?![\\p{L}\\p{N}_/:@#\`-])`,
		flags
	);
}

/** Leaks in a page shown in `lang`. */
export async function findLeaks(page: Page, lang: Lang): Promise<Leak[]> {
	const lines = await visibleText(page);
	const all = catalogueKeys();
	const sentinel = words(lang);
	const leaks: Leak[] = [];
	for (const raw of lines) {
		for (const token of raw.split(/\s+/)) {
			const bare = token.replace(/^[^\w]+|[^\w]+$/g, '');
			if (all.has(bare)) leaks.push({ kind: 'key', hit: bare, text: raw.slice(0, 160) });
		}
		let text = raw;
		for (const allowed of ALLOW[lang]) text = text.replace(allowed, ' ');
		// Quoted titles („…“) and placeholders the operator fills in ([Firmenname]).
		text = text.replace(/„[^“]*“/g, ' ').replace(/\[[^\]]*\]/g, ' ');
		// Bot and family names (`openai:gptbot`), hosts and emails are data.
		text = text.replace(/\S+[:@.]\S+/g, ' ');
		for (const m of text.matchAll(sentinel)) {
			leaks.push({ kind: 'word', hit: m[1], text: raw.slice(0, 160) });
		}
	}
	// One entry per distinct text keeps the report readable.
	const seen = new Set<string>();
	return leaks.filter((l) => {
		const k = `${l.kind}|${l.text}`;
		if (seen.has(k)) return false;
		seen.add(k);
		return true;
	});
}
