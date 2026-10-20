/** Pricing data shared by the landing teaser, the full pricing page, the
 *  onboarding plan step and the terms. Prices, volumes, site limits and the
 *  feature matrix come from `$lib/plans` (generated from apps/control
 *  services/plans.py), so nothing here can drift from what the server
 *  enforces; only the copy is per language. The `de` copy must keep the same
 *  CTAs and FAQ order (i18n.test.ts). */
import { INTL_TAG, i18n, type Locale } from '$lib/i18n/locale.svelte';
import { translate } from '$lib/i18n/translate';
import type { MessageKey } from '$lib/i18n';
import {
	CATALOG,
	COMMISSION_PCT,
	OVERAGE_CENTS_PER_1M,
	TRIAL_DAYS,
	TRIAL_PLAN,
	catalogPlan,
	planAllows,
	type FeatureKey,
	type PlanId
} from '$lib/plans';

export interface Tier {
	/** The control plane's plan id (services/plans.py); drives the sign-up and checkout links. */
	id: PlanId;
	name: string;
	price: string;
	period: string;
	highlight: boolean;
	/** Who the tier is for. */
	audience: string;
	/** Button label for a visitor (leads to sign-up). */
	cta: string;
	/** Button label for someone already signed in (leads to Billing / Checkout). */
	ctaSignedIn: string;
	features: string[];
}

export interface FaqItem {
	/** Stable id, the same in every language. */
	id: string;
	q: string;
	a: string;
}

export interface ComparisonRow {
	label: string;
	values: [string, string, string, string];
}

interface PricingCopy {
	cta: Record<PlanId, string>;
	ctaSignedIn: Record<PlanId, string>;
	/** "Everything in Starter, plus" headers per tier above the new features. */
	plus: Record<PlanId, string | null>;
	period: string;
	rows: { sites: string; requests: string; support: string; overage: string; spendCap: string };
	support: Record<PlanId, string>;
	spendCap: [string, string];
	faq: FaqItem[];
}

/** The highlighted tier: the trial plan, the one most teams end up on. */
export const HIGHLIGHT: PlanId = TRIAL_PLAN;

const EN: PricingCopy = {
	cta: {
		free: 'Start free',
		starter: 'Get started',
		growth: `Start ${TRIAL_DAYS}-day trial`,
		agency: 'Get started'
	},
	ctaSignedIn: {
		free: 'Open Billing',
		starter: 'Choose Starter',
		growth: 'Choose Growth',
		agency: 'Choose Agency'
	},
	plus: {
		free: null,
		starter: 'Everything in Free, plus',
		growth: 'Everything in Starter, plus',
		agency: 'Everything in Growth, plus'
	},
	period: '/mo',
	rows: {
		sites: 'Sites',
		requests: 'Requests / month',
		support: 'Support',
		overage: 'Overage',
		spendCap: 'Spend cap'
	},
	support: {
		free: 'Community',
		starter: 'Email',
		growth: 'Email',
		agency: 'Priority + SLA'
	},
	spendCap: ['n/a', 'You set it'],
	faq: [
		{
			id: 'latency',
			q: 'What does this add to my latency?',
			a: 'Almost nothing. Decisions run against a local fast-path table; the network is only consulted for unknowns. p99 decision time is under 15 ms, with a hard 25 ms timeout — past it, the request is simply allowed through.'
		},
		{
			id: 'down',
			q: 'What happens if Fencepost is down?',
			a: 'Nothing. The middleware fails open: no verdict means no block, and your traffic flows as if we were not there. An outage on our side costs you observability, never uptime.'
		},
		{
			id: 'proxy',
			q: 'Do you proxy my traffic?',
			a: 'No. The middleware runs inside your application and sends request metadata only — never bodies, never responses. There is no DNS change and nothing of ours in your critical path.'
		},
		{
			id: 'gdpr',
			q: 'How do you handle GDPR?',
			a: 'Fencepost acts as a processor, hosted in the EU. IP addresses are truncated before storage and raw data is kept for 30 days. A DPA is included on the Agency tier.'
		},
		{
			id: 'overage',
			q: 'What happens when I go over my volume?',
			a: 'Nothing breaks. Fencepost is fail-open and never cuts you off: requests keep being classified and every additional 1M requests costs {overage}, pro-rated to the cent. A spend cap you set in Billing limits the overage.'
		},
		{
			id: 'free',
			q: 'What does Free include?',
			a: 'Monitor mode on one site with up to 50,000 requests a month and the standard bot catalog: every verdict is recorded as “would have”, nothing is blocked. Enforcement, exports and alerts start with Starter.'
		}
	]
};

const DE: PricingCopy = {
	cta: {
		free: 'Kostenlos starten',
		starter: 'Loslegen',
		growth: `${TRIAL_DAYS} Tage testen`,
		agency: 'Loslegen'
	},
	ctaSignedIn: {
		free: 'Zur Abrechnung',
		starter: 'Starter wählen',
		growth: 'Growth wählen',
		agency: 'Agency wählen'
	},
	plus: {
		free: null,
		starter: 'Alles aus Free, dazu',
		growth: 'Alles aus Starter, dazu',
		agency: 'Alles aus Growth, dazu'
	},
	period: '/Monat',
	rows: {
		sites: 'Websites',
		requests: 'Anfragen / Monat',
		support: 'Support',
		overage: 'Mehrverbrauch',
		spendCap: 'Ausgabenlimit'
	},
	support: {
		free: 'Community',
		starter: 'E-Mail',
		growth: 'E-Mail',
		agency: 'Priorisiert + SLA'
	},
	spendCap: ['entfällt', 'Legen Sie fest'],
	faq: [
		{
			id: 'latency',
			q: 'Wie viel Latenz kommt dazu?',
			a: 'Kaum messbar. Entscheidungen laufen gegen eine lokale Fast-Path-Tabelle; das Netzwerk wird nur bei Unbekanntem gefragt. Die p99-Entscheidungszeit liegt unter 15 ms, mit einem harten Timeout von 25 ms – danach wird die Anfrage einfach durchgelassen.'
		},
		{
			id: 'down',
			q: 'Was passiert, wenn Fencepost ausfällt?',
			a: 'Nichts. Die Middleware ist fail-open: keine Entscheidung heißt keine Sperre, Ihr Traffic fließt, als gäbe es uns nicht. Ein Ausfall bei uns kostet Sie Einblick, nie Verfügbarkeit.'
		},
		{
			id: 'proxy',
			q: 'Leiten Sie meinen Traffic über einen Proxy?',
			a: 'Nein. Die Middleware läuft in Ihrer Anwendung und sendet nur Metadaten der Anfrage – nie Inhalte, nie Antworten. Keine DNS-Änderung, nichts von uns in Ihrem kritischen Pfad.'
		},
		{
			id: 'gdpr',
			q: 'Wie gehen Sie mit der DSGVO um?',
			a: 'Fencepost ist Auftragsverarbeiter mit Hosting in der EU. IP-Adressen werden vor dem Speichern gekürzt, Rohdaten 30 Tage aufbewahrt. Ein Auftragsverarbeitungsvertrag (AVV) ist im Agency-Tarif enthalten.'
		},
		{
			id: 'overage',
			q: 'Was passiert, wenn ich mein Volumen überschreite?',
			a: 'Nichts fällt aus. Fencepost ist fail-open und schaltet nie ab: Anfragen werden weiter klassifiziert, je weitere 1 Mio. Anfragen kosten {overage}, auf den Cent anteilig. Ein Ausgabenlimit in der Abrechnung begrenzt den Mehrverbrauch.'
		},
		{
			id: 'free',
			q: 'Was enthält Free?',
			a: 'Überwachungsmodus für eine Website mit bis zu 50.000 Anfragen im Monat und dem Standard-Bot-Katalog: Jede Entscheidung wird als „hätte“ protokolliert, nichts wird blockiert. Durchsetzen, Exporte und Alarme gibt es ab Starter.'
		}
	]
};

export const PRICING: Record<Locale, PricingCopy> = { en: EN, de: DE };

/** "€29" / "29 €" — whole euros, the way prices are listed. */
export function fmtEurWhole(eur: number, locale: Locale): string {
	return locale === 'de' ? `${eur} €` : `€${eur}`;
}

/** 50,000 / 500,000 / 5M / 15M (en) — 50.000 / 500.000 / 5 Mio. / 15 Mio. (de). */
export function fmtVolume(n: number, locale: Locale): string {
	if (n >= 1_000_000 && n % 1_000_000 === 0) {
		const m = n / 1_000_000;
		return locale === 'de' ? `${m} Mio.` : `${m}M`;
	}
	return n.toLocaleString(INTL_TAG[locale]);
}

function priceOf(id: PlanId, locale: Locale): string {
	const p = catalogPlan(id);
	const amount = fmtEurWhole(p.price_eur, locale);
	return p.price_from ? translate(locale, 'plan.priceFrom', { price: amount }) : amount;
}

/** The overage rate as listed: "€12" / "12 €". */
export function overagePrice(locale: Locale): string {
	return fmtEurWhole(OVERAGE_CENTS_PER_1M / 100, locale);
}

function featureLabel(key: FeatureKey, locale: Locale): string {
	return translate(locale, `plan.feature.${key}` as MessageKey);
}

function sitesLabel(id: PlanId, locale: Locale): string {
	const max = catalogPlan(id).max_sites;
	return max === null
		? translate(locale, 'plan.unlimitedSites')
		: translate(locale, 'plan.sites', { count: max });
}

function requestsLabel(id: PlanId, locale: Locale): string {
	const p = catalogPlan(id);
	return translate(locale, p.price_from ? 'plan.requestsFrom' : 'plan.requests', {
		n: fmtVolume(p.included_requests, locale)
	});
}

/** The features a tier adds over the one below it, in matrix order. */
export function newFeatures(id: PlanId): FeatureKey[] {
	return CATALOG.features.filter((f) => f.min_plan === id).map((f) => f.key);
}

function buildTiers(locale: Locale): Tier[] {
	const c = PRICING[locale];
	return CATALOG.plans.map((p) => {
		const features = [sitesLabel(p.id, locale), requestsLabel(p.id, locale)];
		if (p.id === 'free') {
			features.push(
				translate(locale, 'plan.monitorOnly'),
				translate(locale, 'plan.catalog'),
				translate(locale, 'plan.community')
			);
		} else {
			const plus = c.plus[p.id];
			if (plus) features.push(plus);
			features.push(...newFeatures(p.id).map((k) => featureLabel(k, locale)));
			if (p.id === 'growth') features.push(translate(locale, 'plan.customRules'));
		}
		return {
			id: p.id,
			name: translate(locale, `plan.name.${p.id}` as MessageKey),
			price: priceOf(p.id, locale),
			period: c.period,
			highlight: p.id === HIGHLIGHT,
			audience: translate(locale, `plan.audience.${p.id}` as MessageKey),
			cta: c.cta[p.id],
			ctaSignedIn: c.ctaSignedIn[p.id],
			features
		};
	});
}

function four(fn: (id: PlanId) => string): [string, string, string, string] {
	return CATALOG.plans.map((p) => fn(p.id)) as [string, string, string, string];
}

/** The comparison table: limits, one row per matrix feature (✓ / —), support, overage. */
function buildComparison(locale: Locale): ComparisonRow[] {
	const c = PRICING[locale];
	const rows: ComparisonRow[] = [
		{ label: c.rows.sites, values: four((id) => sitesLabel(id, locale)) },
		{
			label: c.rows.requests,
			values: four((id) => {
				const p = catalogPlan(id);
				const v = fmtVolume(p.included_requests, locale);
				return p.price_from ? translate(locale, 'plan.priceFrom', { price: v }) : v;
			})
		}
	];
	for (const f of CATALOG.features) {
		rows.push({
			label: featureLabel(f.key, locale),
			values: four((id) => (planAllows(id, f.key) ? '✓' : '—'))
		});
	}
	const rate = `${overagePrice(locale)} / 1M`;
	rows.push(
		{ label: c.rows.support, values: four((id) => c.support[id]) },
		{ label: c.rows.overage, values: four((id) => (id === 'free' ? '—' : rate)) },
		{
			label: c.rows.spendCap,
			values: four((id) => (id === 'free' ? c.spendCap[0] : c.spendCap[1]))
		}
	);
	return rows;
}

function buildFaq(locale: Locale): FaqItem[] {
	return PRICING[locale].faq.map((f) => ({
		...f,
		a: f.a.replace('{overage}', overagePrice(locale))
	}));
}

/** The English tiers: plan names and prices for the legal texts and tests. */
export const TIERS: Tier[] = buildTiers('en');
export const tiersFor = buildTiers;
export const comparisonFor = buildComparison;

export function overageNoteFor(locale: Locale): string {
	return translate(locale, 'plan.overage', { price: overagePrice(locale) });
}
export function commissionNoteFor(locale: Locale): string {
	return translate(locale, 'plan.commission', { pct: COMMISSION_PCT });
}
export function trialNoteFor(locale: Locale): string {
	return translate(locale, 'plan.trialNote', {
		days: TRIAL_DAYS,
		plan: translate(locale, `plan.name.${TRIAL_PLAN}` as MessageKey)
	});
}

/** Copy in the current UI language (reactive inside components). */
export const tiers = (): Tier[] => buildTiers(i18n.locale);
export const overageNote = (): string => overageNoteFor(i18n.locale);
export const commissionNote = (): string => commissionNoteFor(i18n.locale);
export const trialNote = (): string => trialNoteFor(i18n.locale);
export const comparison = (): ComparisonRow[] => buildComparison(i18n.locale);
export const faq = (): FaqItem[] => buildFaq(i18n.locale);
