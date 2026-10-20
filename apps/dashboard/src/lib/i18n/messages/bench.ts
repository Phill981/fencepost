import type { Translation } from '../types';

/** Benchmarks, recommendations, consent, most-scraped panel. */
export const en = {
	'bench.reason.no_consent':
		'Benchmarks are opt-in. Turn on benchmark sharing in Settings to compare with similar sites.',
	'bench.reason.no_clickhouse': 'Benchmarks need traffic data (ClickHouse is not configured).',
	'bench.reason.data_unavailable': 'Traffic data is temporarily unavailable.',
	'bench.reason.unavailable': 'Benchmarks are temporarily unavailable.',
	'bench.reason.few_sites': 'Not enough consenting sites yet ({n}/{k})',
	'bench.reason.few_orgs': 'Not enough consenting organizations yet ({n}/{k})',
	'bench.cohort.all': 'All consenting sites',
	'bench.cohort.tier': 'Consenting sites on the {plan} plan',
	'bench.cohort.size': '{range} sites',
	'bench.cohort.allInline': 'all consenting sites',
	'bench.cohort.tierInline': 'consenting sites on the {plan} plan',
	'bench.share.0':
		'Per-site shares of your traffic: automated, verified AI crawlers, unverified automation, blocked, and AI-assistant referrals (percentages, not counts)',
	'bench.share.1':
		'The action your current policy takes per family group and per bot family (block / limit / allow)',
	'bench.share.2': 'Your plan tier, to compare like with like',
	'bench.never.0': 'Routes or page paths',
	'bench.never.1': 'IP addresses, ASNs, countries, fingerprints or user agents',
	'bench.never.2': 'Request counts of any kind',
	'bench.never.3': 'Site names, domains, org names or ids',
	'bench.title': 'Benchmarks',
	'bench.demoData': 'demo data',
	'bench.demo': 'demo',
	'bench.footnote':
		"Only anonymized shares from sites that opted in, never fewer than 5 sites from 3 organizations. Your own organization's sites are left out.",
	'bench.notEnough': 'Not enough data to compare yet',
	'bench.off': 'Benchmarks are off for your org',
	'bench.settings': 'Benchmark settings',
	'bench.appearOnce':
		'Numbers appear once at least {min} sites from 3 or more organizations share anonymized aggregates. Nothing is estimated in the meantime.',
	'bench.vs': 'vs',
	'bench.you': 'you',
	'bench.median': 'median {v}',
	'bench.trackLabel': '{label}: you {site}, cohort median {median}, typical {p25}–{p75}',
	'bench.typical': 'Typical {p25}–{p75}',
	'bench.noTraffic': 'no traffic in this range',
	'bench.higher': 'higher than {p}% of similar sites',
	'bench.lower': 'lower than {p}% of similar sites',
	'bench.metric.automated': 'Automated share',
	'bench.metric.verifiedAi': 'Verified AI crawlers',
	'bench.metric.unverified': 'Unverified automation',
	'bench.metric.blocked': 'Blocked share',
	'bench.metric.aiReferral': 'AI-assistant referrals',
	'bench.verb.allow': 'Allow',
	'bench.verb.limit': 'Rate-limit',
	'bench.verb.block': 'Block',
	'bench.applySummary':
		'{verb} {name} ({family}) site-wide — a family override that replaces your current {current}; policy v+1 ships to SDKs within 60 s',
	'bench.applyFailed': 'Could not apply the {name} override. Admin role required.',
	'bench.recTitle': 'Recommended for you',
	'bench.recEmpty': 'Your policy matches what most similar sites do ({cohort}, {size}).',
	'bench.recIntro':
		'Where at least {pct}% of {cohort} ({size}) treat a bot you see differently. Search engines are never suggested for blocking.',
	'bench.recText': '{pct}% of similar sites {action} {name} (you: {current})',
	'bench.stricter': 'stricter',
	'bench.looser': 'looser',
	'bench.thanPolicy': '{direction} than your policy',
	'bench.apply': 'Apply {action}',
	'bench.applying': 'Applying…',
	'bench.appliedDemo': 'Applied (demo — nothing changed). SDKs pick it up within 60 s.',
	'bench.applied': 'Applied as policy v{version}. SDKs pick it up within 60 s.',
	'bench.consentTitle': 'Benchmarks & recommendations',
	'bench.loadFailed': 'Could not load the benchmark setting.',
	'bench.changeFailed': 'Could not change the setting. Owner or admin role required.',
	'bench.lead':
		'Compare your bot traffic with similar sites and get policy suggestions such as "88% of similar sites block Bytespider". It is give-to-get: only organizations that share can see benchmarks. Off by default.',
	'bench.shared': 'What is shared, as anonymized aggregates',
	'bench.neverShared': 'Never shared',
	'bench.minimum':
		"No number is ever shown from fewer than {sites} sites across {orgs} organizations, and your own organization's sites are never part of the cohort you see.",
	'bench.sharingOn': 'Sharing: on',
	'bench.sharingOff': 'Sharing: off',
	'bench.stopSharingEllipsis': 'Stop sharing…',
	'bench.share': 'Share and see benchmarks',
	'bench.stopSummary':
		'Stop sharing — your sites leave every cohort at once, and Benchmarks and Recommendations turn off for your org.',
	'bench.stopSharing': 'Stop sharing',
	'scraped.title': 'Most scraped pages',
	'scraped.empty': 'Nothing scraped yet',
	'scraped.emptyBody':
		'Routes appear here once automated clients (anything but humans and verified search engines) request them.',
	'scraped.route': 'Route',
	'scraped.automatedRequests': 'Automated requests',
	'scraped.families': 'Families',
	'scraped.topFamily': 'Top family',
	'scraped.automatedShare': 'Automated share',
	'scraped.footnote':
		"Automated = everything except humans and verified search engines. Share is of each route's total requests."
};

export const de: Translation<typeof en> = {
	'bench.reason.no_consent':
		'Benchmarks sind freiwillig. Schalten Sie in den Einstellungen das Teilen von Benchmarks ein, um sich mit ähnlichen Websites zu vergleichen.',
	'bench.reason.no_clickhouse':
		'Benchmarks brauchen Traffic-Daten (ClickHouse ist nicht eingerichtet).',
	'bench.reason.data_unavailable': 'Die Traffic-Daten sind vorübergehend nicht verfügbar.',
	'bench.reason.unavailable': 'Benchmarks sind vorübergehend nicht verfügbar.',
	'bench.reason.few_sites': 'Noch nicht genug teilnehmende Websites ({n}/{k})',
	'bench.reason.few_orgs': 'Noch nicht genug teilnehmende Organisationen ({n}/{k})',
	'bench.cohort.all': 'Alle teilnehmenden Websites',
	'bench.cohort.tier': 'Teilnehmende Websites im Tarif {plan}',
	'bench.cohort.size': '{range} Websites',
	'bench.cohort.allInline': 'allen teilnehmenden Websites',
	'bench.cohort.tierInline': 'den teilnehmenden Websites im Tarif {plan}',
	'bench.share.0':
		'Anteile Ihres Traffics je Website: automatisiert, verifizierte KI-Crawler, nicht verifizierte Automatisierung, blockiert und Verweise von KI-Assistenten (Prozentwerte, keine Zahlen)',
	'bench.share.1':
		'Die Aktion, die Ihre aktuelle Richtlinie je Familiengruppe und je Bot-Familie ausführt (blockieren / drosseln / zulassen)',
	'bench.share.2': 'Ihre Tarifstufe, damit Gleiches mit Gleichem verglichen wird',
	'bench.never.0': 'Routen oder Seitenpfade',
	'bench.never.1': 'IP-Adressen, ASNs, Länder, Fingerprints oder User-Agents',
	'bench.never.2': 'Anfragezahlen jeder Art',
	'bench.never.3': 'Namen von Websites, Domains, Organisationsnamen oder IDs',
	'bench.title': 'Benchmarks',
	'bench.demoData': 'Demodaten',
	'bench.demo': 'Demo',
	'bench.footnote':
		'Nur anonymisierte Anteile von Websites, die zugestimmt haben – nie weniger als 5 Websites aus 3 Organisationen. Die Websites Ihrer eigenen Organisation sind ausgenommen.',
	'bench.notEnough': 'Noch nicht genug Daten für einen Vergleich',
	'bench.off': 'Benchmarks sind für Ihre Organisation deaktiviert',
	'bench.settings': 'Benchmark-Einstellungen',
	'bench.appearOnce':
		'Werte erscheinen, sobald mindestens {min} Websites aus 3 oder mehr Organisationen anonymisierte Aggregate teilen. Bis dahin wird nichts geschätzt.',
	'bench.vs': 'ggü.',
	'bench.you': 'Sie',
	'bench.median': 'Median {v}',
	'bench.trackLabel':
		'{label}: Sie {site}, Median der Vergleichsgruppe {median}, typisch {p25}–{p75}',
	'bench.typical': 'Typisch {p25}–{p75}',
	'bench.noTraffic': 'kein Traffic in diesem Zeitraum',
	'bench.higher': 'höher als bei {p} % ähnlicher Websites',
	'bench.lower': 'niedriger als bei {p} % ähnlicher Websites',
	'bench.metric.automated': 'Automatisierter Anteil',
	'bench.metric.verifiedAi': 'Verifizierte KI-Crawler',
	'bench.metric.unverified': 'Nicht verifizierte Automatisierung',
	'bench.metric.blocked': 'Blockierter Anteil',
	'bench.metric.aiReferral': 'Verweise von KI-Assistenten',
	'bench.verb.allow': 'Zulassen',
	'bench.verb.limit': 'Drosseln',
	'bench.verb.block': 'Blockieren',
	'bench.applySummary':
		'{verb}: {name} ({family}) auf der ganzen Website – eine Familien-Ausnahme, die Ihre aktuelle Aktion „{current}“ ersetzt; Richtlinie v+1 erreicht die SDKs innerhalb von 60 s',
	'bench.applyFailed':
		'Die Ausnahme für {name} konnte nicht angewendet werden. Admin-Rolle erforderlich.',
	'bench.recTitle': 'Empfehlungen für Sie',
	'bench.recEmpty':
		'Ihre Richtlinie entspricht dem, was die meisten ähnlichen Websites tun ({cohort}, {size}).',
	'bench.recIntro':
		'Wo mindestens {pct} % von {cohort} ({size}) einen Bot, den Sie sehen, anders behandeln. Suchmaschinen werden nie zum Blockieren vorgeschlagen.',
	'bench.recText': '{pct} % ähnlicher Websites: {name} {action} (Sie: {current})',
	'bench.stricter': 'strenger',
	'bench.looser': 'lockerer',
	'bench.thanPolicy': '{direction} als Ihre Richtlinie',
	'bench.apply': '{action} anwenden',
	'bench.applying': 'Wird angewendet …',
	'bench.appliedDemo':
		'Angewendet (Demo – nichts wurde geändert). Die SDKs übernehmen es innerhalb von 60 s.',
	'bench.applied':
		'Als Richtlinie v{version} angewendet. Die SDKs übernehmen sie innerhalb von 60 s.',
	'bench.consentTitle': 'Benchmarks & Empfehlungen',
	'bench.loadFailed': 'Die Benchmark-Einstellung konnte nicht geladen werden.',
	'bench.changeFailed':
		'Die Einstellung konnte nicht geändert werden. Inhaber- oder Admin-Rolle erforderlich.',
	'bench.lead':
		'Vergleichen Sie Ihren Bot-Traffic mit ähnlichen Websites und erhalten Sie Richtlinien-Vorschläge wie „88 % ähnlicher Websites blockieren Bytespider“. Das Prinzip ist Geben und Nehmen: Nur Organisationen, die teilen, sehen Benchmarks. Standardmäßig deaktiviert.',
	'bench.shared': 'Was als anonymisierte Aggregate geteilt wird',
	'bench.neverShared': 'Wird nie geteilt',
	'bench.minimum':
		'Kein Wert wird aus weniger als {sites} Websites von {orgs} Organisationen angezeigt, und die Websites Ihrer eigenen Organisation sind nie Teil der Vergleichsgruppe, die Sie sehen.',
	'bench.sharingOn': 'Teilen: an',
	'bench.sharingOff': 'Teilen: aus',
	'bench.stopSharingEllipsis': 'Teilen beenden …',
	'bench.share': 'Teilen und Benchmarks sehen',
	'bench.stopSummary':
		'Teilen beenden – Ihre Websites verlassen sofort jede Vergleichsgruppe, und Benchmarks sowie Empfehlungen werden für Ihre Organisation deaktiviert.',
	'bench.stopSharing': 'Teilen beenden',
	'scraped.title': 'Meistgescrapte Seiten',
	'scraped.empty': 'Noch nichts gescrapt',
	'scraped.emptyBody':
		'Routen erscheinen hier, sobald automatisierte Clients (alles außer Menschen und verifizierten Suchmaschinen) sie abrufen.',
	'scraped.route': 'Route',
	'scraped.automatedRequests': 'Automatisierte Anfragen',
	'scraped.families': 'Familien',
	'scraped.topFamily': 'Top-Familie',
	'scraped.automatedShare': 'Automatisierter Anteil',
	'scraped.footnote':
		'Automatisiert = alles außer Menschen und verifizierten Suchmaschinen. Der Anteil bezieht sich auf alle Anfragen der jeweiligen Route.'
};
