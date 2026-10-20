import type { Translation } from '../types';

/** Plan names, the feature matrix and upgrade hints ($lib/plans, apps/control services/plans.py). */
export const en = {
	'plan.name.free': 'Free',
	'plan.name.starter': 'Starter',
	'plan.name.growth': 'Growth',
	'plan.name.agency': 'Agency',
	'plan.audience.free': 'Indie devs and side projects',
	'plan.audience.starter': 'SaaS and content sites',
	'plan.audience.growth': 'Mid-size publishers and e-commerce',
	'plan.audience.agency': 'Agencies and enterprise',
	'plan.feature.enforce': 'Enforcement: block, limit, cache, tarpit',
	'plan.feature.analytics_export': 'GA4 / Plausible bot-filter exports',
	'plan.feature.alerts': 'Alerts by email and Slack',
	'plan.feature.pay_per_crawl': 'Pay-per-crawl (beta)',
	'plan.feature.benchmarks': 'Benchmarks and industry recommendations',
	'plan.feature.portfolio': 'Multi-tenant portfolio dashboard',
	'plan.feature.white_label': 'White-label PDF / web reports',
	'plan.feature.sla': 'SLA',
	'plan.feature.eu_compute': 'Dedicated EU compute',
	'plan.monitorOnly': 'Monitor mode only (nothing is blocked)',
	'plan.catalog': 'Standard bot catalog',
	'plan.community': 'Community support',
	'plan.emailSupport': 'Email support',
	'plan.prioritySupport': 'Priority support + SLA',
	'plan.customRules': 'Route rules + client challenge',
	'plan.sites': { one: '{count} site', other: '{count} sites' },
	'plan.unlimitedSites': 'Unlimited sites',
	'plan.requests': '{n} requests / month',
	'plan.requestsFrom': 'from {n} requests / month',
	'plan.priceFrom': 'from {price}',
	'plan.overage':
		'{price} per additional 1M requests on paid plans, pro-rated. Fail-open: never a cutoff, traffic keeps flowing.',
	'plan.commission':
		'Pay-per-crawl (beta): Fencepost keeps {pct} % of every settled toll. Settlement is not live yet, nothing is billed.',
	'plan.requestsNote':
		'A request is one classified request, i.e. one decision. The included volume is per organization and month.',
	'plan.trialNote':
		'Every new organization starts with a {days}-day {plan} trial, no card. Afterwards it moves to Free unless you choose a plan.',
	'plan.locked': '{feature} is part of the {plan} plan.',
	'plan.lockedCurrent': 'This organization is on {current}.',
	'plan.upgradeTo': 'Upgrade to {plan}',
	'plan.comparePlans': 'Compare plans',
	'plan.enforceLocked':
		'Free is monitor-only: verdicts are recorded as “would have”, nothing is blocked. Enforcement starts with {plan}.'
};

export const de: Translation<typeof en> = {
	'plan.name.free': 'Free',
	'plan.name.starter': 'Starter',
	'plan.name.growth': 'Growth',
	'plan.name.agency': 'Agency',
	'plan.audience.free': 'Indie-Entwickler und Nebenprojekte',
	'plan.audience.starter': 'SaaS- und Content-Websites',
	'plan.audience.growth': 'Mittelgroße Verlage und E-Commerce',
	'plan.audience.agency': 'Agenturen und Unternehmen',
	'plan.feature.enforce': 'Durchsetzen: blockieren, drosseln, cachen, verzögern',
	'plan.feature.analytics_export': 'Bot-Filter-Exporte für GA4 / Plausible',
	'plan.feature.alerts': 'Alarme per E-Mail und Slack',
	'plan.feature.pay_per_crawl': 'Pay-per-Crawl (Beta)',
	'plan.feature.benchmarks': 'Benchmarks und Branchenempfehlungen',
	'plan.feature.portfolio': 'Mandantenfähiges Portfolio-Dashboard',
	'plan.feature.white_label': 'White-Label-Berichte (PDF / Web)',
	'plan.feature.sla': 'SLA',
	'plan.feature.eu_compute': 'Dedizierte Rechenkapazität in der EU',
	'plan.monitorOnly': 'Nur Überwachungsmodus (nichts wird blockiert)',
	'plan.catalog': 'Standard-Bot-Katalog',
	'plan.community': 'Community-Support',
	'plan.emailSupport': 'Support per E-Mail',
	'plan.prioritySupport': 'Priorisierter Support + SLA',
	'plan.customRules': 'Routenregeln + Client-Challenge',
	'plan.sites': { one: '{count} Website', other: '{count} Websites' },
	'plan.unlimitedSites': 'Unbegrenzte Websites',
	'plan.requests': '{n} Anfragen / Monat',
	'plan.requestsFrom': 'ab {n} Anfragen / Monat',
	'plan.priceFrom': 'ab {price}',
	'plan.overage':
		'{price} je weitere 1 Mio. Anfragen in kostenpflichtigen Tarifen, anteilig berechnet. Fail-open: nie eine Abschaltung, der Traffic fließt weiter.',
	'plan.commission':
		'Pay-per-Crawl (Beta): Fencepost behält {pct} % jeder abgerechneten Gebühr. Die Abrechnung ist noch nicht live, es wird nichts verrechnet.',
	'plan.requestsNote':
		'Eine Anfrage ist eine klassifizierte Anfrage, also eine Entscheidung. Das enthaltene Volumen gilt je Organisation und Monat.',
	'plan.trialNote':
		'Jede neue Organisation startet mit {days} Tagen {plan} zum Testen, ohne Kreditkarte. Danach wechselt sie zu Free, sofern Sie keinen Tarif wählen.',
	'plan.locked': '{feature} ist Teil des Tarifs {plan}.',
	'plan.lockedCurrent': 'Diese Organisation nutzt {current}.',
	'plan.upgradeTo': 'Auf {plan} upgraden',
	'plan.comparePlans': 'Tarife vergleichen',
	'plan.enforceLocked':
		'Free ist reine Überwachung: Entscheidungen werden als „hätte“ protokolliert, nichts wird blockiert. Durchsetzen gibt es ab {plan}.'
};
