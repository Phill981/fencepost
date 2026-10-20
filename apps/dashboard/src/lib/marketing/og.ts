/**
 * OG image cards (1200×630 PNG) of the marketing site: which pages get one,
 * their URLs and the text on each card, per language. The PNGs are rendered
 * at build time by the prerendered endpoint `/og/<lang>/<key>.png`
 * (src/routes/og/[lang]/[key].png, rendering in $lib/server/og.ts). Pure.
 */
import { LOCALES, translate, type Locale, type MessageKey } from '$lib/i18n';
import { GUIDES, guideBySlug } from '$lib/resources/guides';
import { DEFAULT_ACTION, DIRECTORY_SLUGS, familyBySlug } from './directory';
import { localizedPath } from './lang';
import { SHOW_AGENCIES, SITE_ORIGIN, absoluteUrl } from './site';

export interface OgCard {
	/** Small line above the title (section, operator). */
	eyebrow: string;
	title: string;
	description: string;
	/** Host + path as printed at the bottom, e.g. `fencepost.dev/de/pricing`. */
	url: string;
	/** Optional badge bottom right (a directory page's default action). */
	pill?: string;
}

/** Pages with a card of their own, keyed by unprefixed path. */
const STATIC_CARDS: Record<string, string> = {
	'/': 'home',
	'/pricing': 'pricing',
	'/crawlers': 'crawlers',
	'/radar': 'radar',
	'/gdpr': 'gdpr',
	'/resources': 'resources',
	'/docs': 'docs',
	...(SHOW_AGENCIES ? { '/agencies': 'agencies' } : {})
};

/** The card key of a page: its own, else its section's, else the landing page's. */
export function ogKey(path: string): string {
	const p = path.replace(/\/+$/, '') || '/';
	if (STATIC_CARDS[p]) return STATIC_CARDS[p];
	const bot = /^\/bots\/([^/]+)$/.exec(p);
	if (bot && familyBySlug(bot[1])) return `bots-${bot[1]}`;
	const guide = /^\/resources\/([^/]+)$/.exec(p);
	if (guide && guideBySlug(guide[1])) return `guide-${guide[1]}`;
	if (p.startsWith('/docs/')) return 'docs';
	return 'home';
}

/** Every card key (one PNG per key and language). */
export function ogKeys(): string[] {
	return [
		...Object.values(STATIC_CARDS),
		...DIRECTORY_SLUGS.map((s) => `bots-${s}`),
		...GUIDES.map((g) => `guide-${g.slug}`)
	];
}

/** Prerender entries of the card endpoint. */
export function ogEntries(): { lang: Locale; key: string }[] {
	return LOCALES.flatMap((lang) => ogKeys().map((key) => ({ lang, key })));
}

export function ogImagePath(path: string, lang: Locale): string {
	return `/og/${lang}/${ogKey(path)}.png`;
}

export function ogImageUrl(path: string, lang: Locale): string {
	return absoluteUrl(ogImagePath(path, lang));
}

const HOST = SITE_ORIGIN.replace(/^https?:\/\//, '');

function staticCard(
	lang: Locale,
	path: string,
	eyebrow: MessageKey,
	title: MessageKey | string[],
	description: MessageKey
): OgCard {
	const tr = (k: MessageKey) => translate(lang, k);
	return {
		eyebrow: tr(eyebrow),
		title: Array.isArray(title) ? title.map((k) => tr(k as MessageKey)).join(' ') : tr(title),
		description: tr(description),
		url: HOST + (localizedPath(path, lang) === '/' ? '' : localizedPath(path, lang))
	};
}

/** The text of one card, or null for an unknown key. */
export function ogCard(key: string, lang: Locale): OgCard | null {
	switch (key) {
		case 'home':
			return staticCard(lang, '/', 'home.eyebrow', ['home.h1a', 'home.h1b'], 'home.description');
		case 'pricing':
			return staticCard(lang, '/pricing', 'site.pricing', 'pricing.h1', 'pricing.sub');
		case 'crawlers':
			return staticCard(lang, '/crawlers', 'site.botDirectory', 'crawl.h1', 'crawl.description');
		case 'radar':
			return staticCard(lang, '/radar', 'radar.eyebrow', 'radar.h1', 'radar.description');
		case 'gdpr':
			return staticCard(lang, '/gdpr', 'gdpr.eyebrow', 'gdpr.h1', 'gdpr.description');
		case 'resources':
			return staticCard(lang, '/resources', 'pos.res.eyebrow', 'pos.res.h1', 'pos.res.description');
		case 'docs':
			return staticCard(lang, '/docs', 'site.docs', 'docs.h1', 'docs.description');
		case 'agencies':
			return SHOW_AGENCIES
				? staticCard(lang, '/agencies', 'site.agencies', 'ag.h1', 'ag.description')
				: null;
	}
	if (key.startsWith('bots-')) {
		const slug = key.slice(5);
		const f = familyBySlug(slug);
		if (!f) return null;
		const action = DEFAULT_ACTION[f.purpose];
		return {
			eyebrow: translate(lang, 'dir.eyebrow', { operator: f.operator }),
			title: f.name,
			description: translate(lang, `crawl.explain.${f.purpose}`),
			url: HOST + localizedPath(`/bots/${slug}`, lang),
			pill: translate(lang, 'site.ogDefault', {
				action: translate(lang, `dir.default.${action}`)
			})
		};
	}
	if (key.startsWith('guide-')) {
		const g = guideBySlug(key.slice(6));
		if (!g) return null;
		const body = g.body[lang];
		return {
			eyebrow: translate(lang, 'pos.res.eyebrow'),
			title: body.title,
			description: body.lead,
			url: HOST + localizedPath(`/resources/${g.slug}`, lang),
			pill: translate(lang, 'pos.res.minutes', { count: g.minutes })
		};
	}
	return null;
}
