/** Pricing data shared by the landing teaser and the full pricing page, in
 *  every UI language. Names and prices are identical across languages; the
 *  `de` copy must keep the same tiers, rows and FAQ order (i18n.test.ts). */
import { i18n, type Locale } from '$lib/i18n/locale.svelte';
import type { PlanId } from '$lib/types';

export interface Tier {
	/** The control plane's plan id (services/plans.py); drives the sign-up and checkout links. */
	id: PlanId;
	name: string;
	price: string;
	period: string;
	highlight: boolean;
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

interface PricingCopy {
	tiers: Tier[];
	overage: string;
	comparison: Array<{ label: string; values: [string, string, string, string] }>;
	faq: FaqItem[];
}

const EN: PricingCopy = {
	tiers: [
		{
			id: 'free',
			name: 'Free',
			price: '€0',
			period: '',
			highlight: false,
			cta: 'Start free',
			ctaSignedIn: 'Open Billing',
			features: ['1 site', '500k decisions/mo', 'Monitor + block known AI crawlers', '7-day data']
		},
		{
			id: 'starter',
			name: 'Starter',
			price: '€19',
			period: '/mo',
			highlight: false,
			cta: 'Get started',
			ctaSignedIn: 'Choose Starter',
			features: ['3 sites', '5M decisions/mo', 'All actions', 'Alerts', '30-day data']
		},
		{
			id: 'growth',
			name: 'Growth',
			price: '€79',
			period: '/mo',
			highlight: true,
			cta: 'Start 14-day trial',
			ctaSignedIn: 'Choose Growth',
			features: [
				'10 sites',
				'30M decisions/mo',
				'Behavioural layer',
				'Client challenge',
				'Management API',
				'Slack alerts',
				'13-month rollups'
			]
		},
		{
			id: 'scale',
			name: 'Scale',
			price: '€249',
			period: '/mo',
			highlight: false,
			cta: 'Get started',
			ctaSignedIn: 'Choose Scale',
			features: [
				'Unlimited sites',
				'150M decisions/mo',
				'Shared reputation',
				'Priority support',
				'DPA',
				'US PoP'
			]
		}
	],
	overage:
		'Overage €1 per 100k decisions on paid tiers, with a spend cap you set. 14-day Growth trial on signup, no card.',
	comparison: [
		{ label: 'Sites', values: ['1', '3', '10', 'Unlimited'] },
		{ label: 'Decisions / month', values: ['500k', '5M', '30M', '150M'] },
		{
			label: 'Actions',
			values: ['Monitor + block known AI crawlers', 'All actions', 'All actions', 'All actions']
		},
		{ label: 'Data retention', values: ['7 days', '30 days', '30 days', '30 days'] },
		{ label: '13-month rollups', values: ['—', '—', '✓', '✓'] },
		{ label: 'Alerts', values: ['—', 'Email', 'Email + Slack', 'Email + Slack'] },
		{ label: 'Behavioural layer', values: ['—', '—', '✓', '✓'] },
		{ label: 'Client challenge', values: ['—', '—', '✓', '✓'] },
		{ label: 'Management API', values: ['—', '—', '✓', '✓'] },
		{ label: 'Shared reputation', values: ['—', '—', '—', '✓'] },
		{ label: 'Priority support', values: ['—', '—', '—', '✓'] },
		{ label: 'DPA', values: ['—', '—', '—', '✓'] },
		{ label: 'US PoP', values: ['—', '—', '—', '✓'] },
		{
			label: 'Overage',
			values: ['—', '€1 / 100k decisions', '€1 / 100k decisions', '€1 / 100k decisions']
		},
		{ label: 'Spend cap', values: ['n/a', 'You set it', 'You set it', 'You set it'] }
	],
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
			a: 'Fencepost acts as a processor, hosted in the EU. IP addresses are truncated before storage and raw data is kept for 30 days. A DPA is included on the Scale tier.'
		}
	]
};

const DE: PricingCopy = {
	tiers: [
		{
			id: 'free',
			name: 'Free',
			price: '0 €',
			period: '',
			highlight: false,
			cta: 'Kostenlos starten',
			ctaSignedIn: 'Zur Abrechnung',
			features: [
				'1 Website',
				'500.000 Entscheidungen/Monat',
				'Überwachen + bekannte KI-Crawler blockieren',
				'Daten 7 Tage'
			]
		},
		{
			id: 'starter',
			name: 'Starter',
			price: '19 €',
			period: '/Monat',
			highlight: false,
			cta: 'Loslegen',
			ctaSignedIn: 'Starter wählen',
			features: [
				'3 Websites',
				'5 Mio. Entscheidungen/Monat',
				'Alle Aktionen',
				'Alarme',
				'Daten 30 Tage'
			]
		},
		{
			id: 'growth',
			name: 'Growth',
			price: '79 €',
			period: '/Monat',
			highlight: true,
			cta: '14 Tage testen',
			ctaSignedIn: 'Growth wählen',
			features: [
				'10 Websites',
				'30 Mio. Entscheidungen/Monat',
				'Verhaltensanalyse',
				'Client-Challenge',
				'Management-API',
				'Slack-Alarme',
				'Monatswerte für 13 Monate'
			]
		},
		{
			id: 'scale',
			name: 'Scale',
			price: '249 €',
			period: '/Monat',
			highlight: false,
			cta: 'Loslegen',
			ctaSignedIn: 'Scale wählen',
			features: [
				'Unbegrenzte Websites',
				'150 Mio. Entscheidungen/Monat',
				'Geteilte Reputation',
				'Priorisierter Support',
				'AVV (Auftragsverarbeitung)',
				'US-PoP'
			]
		}
	],
	overage:
		'Mehrverbrauch 1 € je 100.000 Entscheidungen in den kostenpflichtigen Tarifen, mit einem Ausgabenlimit, das Sie festlegen. 14 Tage Growth zum Testen nach der Registrierung, ohne Kreditkarte.',
	comparison: [
		{ label: 'Websites', values: ['1', '3', '10', 'Unbegrenzt'] },
		{ label: 'Entscheidungen / Monat', values: ['500.000', '5 Mio.', '30 Mio.', '150 Mio.'] },
		{
			label: 'Aktionen',
			values: [
				'Überwachen + bekannte KI-Crawler blockieren',
				'Alle Aktionen',
				'Alle Aktionen',
				'Alle Aktionen'
			]
		},
		{ label: 'Datenaufbewahrung', values: ['7 Tage', '30 Tage', '30 Tage', '30 Tage'] },
		{ label: 'Monatswerte für 13 Monate', values: ['—', '—', '✓', '✓'] },
		{ label: 'Alarme', values: ['—', 'E-Mail', 'E-Mail + Slack', 'E-Mail + Slack'] },
		{ label: 'Verhaltensanalyse', values: ['—', '—', '✓', '✓'] },
		{ label: 'Client-Challenge', values: ['—', '—', '✓', '✓'] },
		{ label: 'Management-API', values: ['—', '—', '✓', '✓'] },
		{ label: 'Geteilte Reputation', values: ['—', '—', '—', '✓'] },
		{ label: 'Priorisierter Support', values: ['—', '—', '—', '✓'] },
		{ label: 'AVV', values: ['—', '—', '—', '✓'] },
		{ label: 'US-PoP', values: ['—', '—', '—', '✓'] },
		{
			label: 'Mehrverbrauch',
			values: ['—', '1 € / 100.000', '1 € / 100.000', '1 € / 100.000']
		},
		{
			label: 'Ausgabenlimit',
			values: ['entfällt', 'Legen Sie fest', 'Legen Sie fest', 'Legen Sie fest']
		}
	],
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
			a: 'Fencepost ist Auftragsverarbeiter mit Hosting in der EU. IP-Adressen werden vor dem Speichern gekürzt, Rohdaten 30 Tage aufbewahrt. Ein Auftragsverarbeitungsvertrag (AVV) ist im Scale-Tarif enthalten.'
		}
	]
};

export const PRICING: Record<Locale, PricingCopy> = { en: EN, de: DE };

/** The English tiers: plan names and prices for the legal texts and tests. */
export const TIERS: Tier[] = EN.tiers;

/** Copy in the current UI language (reactive inside components). */
export const tiers = (): Tier[] => PRICING[i18n.locale].tiers;
export const overageNote = (): string => PRICING[i18n.locale].overage;
export const comparison = () => PRICING[i18n.locale].comparison;
export const faq = (): FaqItem[] => PRICING[i18n.locale].faq;
