import type { Translation } from '../types';

/** Landing page (/) and the pricing page chrome. */
export const en = {
	'home.title': "Fencepost — Know what's crawling you. Then decide.",
	'home.description':
		'One middleware install shows you every AI crawler on your site, by name. Monitor first, then block, limit or challenge per route. No DNS change, no enterprise contract.',
	'home.h1a': "Know what's crawling you.",
	'home.h1b': 'Then decide.',
	'home.sub':
		'One middleware install. Every AI crawler, by name. No DNS change, no enterprise contract.',
	'home.openDashboard': 'Open the dashboard',
	'home.seePricing': 'See pricing',
	'home.facts': 'Product facts',
	'home.stat.families': 'crawler families in the operator table',
	'home.stat.actions': 'verdict actions: allow, monitor, limit, challenge, block',
	'home.stat.p99': 'decision time on the fast path',
	'home.stat.timeout': 'hard timeout — then the request is allowed through',
	'home.how': 'How it works',
	'home.step1': 'Install in minutes',
	'home.step1Body':
		'One package, two lines, shipped with your next deploy. The SDK classifies every request locally against the fast-path table — no DNS change, nothing in front of your origin, nothing new in your critical path.',
	'home.step2': 'Blocking from the first request',
	'home.step2Body':
		'The versioned operator table identifies GPTBot, ClaudeBot, Bytespider and {n} other families on their very first request — and the default policy can block known AI training crawlers from day one. Verified search engines always pass.',
	'home.step3': 'Tune the long tail with evidence',
	'home.step3Body':
		'For the unverified rest — headless browsers, HTTP libraries, the odd unknown UA — monitor mode records what every rule would have done. When the log looks right, flip a route from monitor to enforce in the dashboard. No redeploy.',
	'home.whatYouGet': 'What you get',
	'home.f.crawler.title': 'Every crawler by name',
	'home.f.crawler.body':
		'GPTBot, ClaudeBot, Bytespider and the long tail behind them, identified per request and verified against the operator where verification exists.',
	'home.f.crawler.fact': 'verified via rDNS + published IP ranges',
	'home.f.routes.title': 'Per-route policy in code, decided in a dashboard',
	'home.f.routes.body':
		'Route rules ship with your app. Which action each rule takes — allow, limit, block — is flipped in the dashboard without a redeploy.',
	'home.f.routes.fact': 'actions: allow · limit · cache · tarpit · block',
	'home.f.search.title': 'Verified search engines always allowed',
	'home.f.search.body':
		'Googlebot and friends are verified by reverse DNS and always pass, whatever your other rules say. Your SEO is not an experiment.',
	'home.f.search.fact': 'Googlebot, Bingbot, Applebot + {n} more',
	'home.f.failopen.title': 'Fail-open by design',
	'home.f.failopen.body':
		'No verdict in time means the request goes through. Your site never goes down because of us.',
	'home.f.failopen.fact': '25 ms hard timeout, then allow',
	'home.f.monitor.title': 'Monitor first, enforce when sure',
	'home.f.monitor.body':
		'Every rule starts in monitor mode and records what it would have done. You enforce with evidence, not guesses.',
	'home.f.monitor.fact': 'default for the first 7 days',
	'home.f.eu.title': 'EU-hosted, GDPR-clean',
	'home.f.eu.body':
		'Processing in the EU. IPs truncated before storage, 30-day raw retention. Metadata only — never request bodies.',
	'home.f.eu.fact': 'Hetzner DE/FI · IPs truncated after 7 d',
	'home.v.block': 'block',
	'home.v.allow': 'allow',
	'home.v.rdns': 'rDNS verified',
	'home.v.toAllow': '→ allow',
	'home.v.wouldHave': 'would have blocked · 1.2k',
	'home.v.after7': 'after 7 days',
	'home.whoShowsUp': 'Who shows up',
	'home.legend': 'Chip colors by crawler purpose',
	'home.legendTraining': 'training',
	'home.legendSearch': 'search',
	'home.legendAgent': 'agent',
	'home.botStats': '{families} families · {search} verified search engines · {raw} raw tools',
	'home.browse': 'Browse the directory',
	'home.tableNote': 'The operator table is versioned, refreshed daily, and open source.',
	'home.pricing': 'Pricing',
	'home.mostTeams': 'Most teams',
	'home.tag.Free': 'For side projects',
	'home.tag.Starter': 'For solo founders',
	'home.tag.Growth': 'For growing SaaS teams',
	'home.tag.Scale': 'For larger SMBs and agencies',
	'home.seeDetails': 'See details',
	'home.fullPricing': 'Full pricing & comparison',
	'home.questions': 'Questions',
	'home.honestQ': 'Will this stop every scraper?',
	'home.honestA':
		'No. A determined scraper with residential proxies and a real browser can still get through. Fencepost identifies the large majority that never try that hard, makes the rest pay a real cost in time and effort, and records exactly who did what — which is what you need to act.',
	'home.allQuestions': 'All questions',
	'home.ctaTitle': "See who's crawling you by tonight.",
	'home.ctaBody': 'Install in monitor mode over coffee. The dashboard fills within minutes.',

	'pricing.title': 'Pricing — Fencepost',
	'pricing.description':
		'Fencepost pricing: free monitoring and known-crawler blocking, paid tiers from €19/mo. Metered overage with a spend cap you set, 14-day Growth trial, no card.',
	'pricing.h1': 'Pricing',
	'pricing.sub':
		'Decisions are what you pay for — one classified request is one decision. Every tier includes the full operator table and fail-open middleware.',
	'pricing.plans': 'Plans',
	'pricing.compare': 'Feature comparison',
	'pricing.everything': 'Everything, by tier',
	'pricing.feature': 'Feature',
	'pricing.yes': 'included',
	'pricing.no': 'not included',
	'pricing.faq': 'Frequently asked questions',
	'pricing.cta':
		'Start in monitor mode on the free tier — see your own traffic before you decide anything.'
};

export const de: Translation<typeof en> = {
	'home.title': 'Fencepost – Wissen, wer Sie crawlt. Dann entscheiden.',
	'home.description':
		'Eine Middleware-Installation zeigt Ihnen jeden KI-Crawler auf Ihrer Website, mit Namen. Erst überwachen, dann je Route blockieren, drosseln oder herausfordern. Keine DNS-Änderung, kein Enterprise-Vertrag.',
	'home.h1a': 'Wissen, wer Sie crawlt.',
	'home.h1b': 'Dann entscheiden.',
	'home.sub':
		'Eine Middleware-Installation. Jeder KI-Crawler, mit Namen. Keine DNS-Änderung, kein Enterprise-Vertrag.',
	'home.openDashboard': 'Zum Dashboard',
	'home.seePricing': 'Preise ansehen',
	'home.facts': 'Fakten zum Produkt',
	'home.stat.families': 'Crawler-Familien in der Betreiber-Tabelle',
	'home.stat.actions': 'Aktionen: zulassen, überwachen, drosseln, herausfordern, blockieren',
	'home.stat.p99': 'Entscheidungszeit auf dem Fast Path',
	'home.stat.timeout': 'harter Timeout – danach wird die Anfrage durchgelassen',
	'home.how': 'So funktioniert es',
	'home.step1': 'In Minuten installiert',
	'home.step1Body':
		'Ein Paket, zwei Zeilen, mit dem nächsten Deployment ausgeliefert. Das SDK klassifiziert jede Anfrage lokal anhand der Fast-Path-Tabelle – keine DNS-Änderung, nichts vor Ihrem Origin, nichts Neues in Ihrem kritischen Pfad.',
	'home.step2': 'Blockieren ab der ersten Anfrage',
	'home.step2Body':
		'Die versionierte Betreiber-Tabelle erkennt GPTBot, ClaudeBot, Bytespider und {n} weitere Familien schon bei der ersten Anfrage – und die Standardrichtlinie kann bekannte KI-Trainings-Crawler ab Tag eins blockieren. Verifizierte Suchmaschinen kommen immer durch.',
	'home.step3': 'Den Long Tail mit Belegen feinjustieren',
	'home.step3Body':
		'Für den nicht verifizierten Rest – Headless-Browser, HTTP-Bibliotheken, der eine oder andere unbekannte UA – protokolliert der Überwachungsmodus, was jede Regel getan hätte. Passt das Protokoll, stellen Sie eine Route im Dashboard von Überwachen auf Durchsetzen. Ohne neues Deployment.',
	'home.whatYouGet': 'Was Sie bekommen',
	'home.f.crawler.title': 'Jeder Crawler mit Namen',
	'home.f.crawler.body':
		'GPTBot, ClaudeBot, Bytespider und der Long Tail dahinter – pro Anfrage erkannt und beim Betreiber verifiziert, wo Verifizierung möglich ist.',
	'home.f.crawler.fact': 'verifiziert per rDNS + veröffentlichten IP-Bereichen',
	'home.f.routes.title': 'Richtlinie je Route im Code, entschieden im Dashboard',
	'home.f.routes.body':
		'Routenregeln werden mit Ihrer App ausgeliefert. Welche Aktion eine Regel ausführt – zulassen, drosseln, blockieren – stellen Sie im Dashboard um, ohne neues Deployment.',
	'home.f.routes.fact': 'Aktionen: zulassen · drosseln · Cache · Tarpit · blockieren',
	'home.f.search.title': 'Verifizierte Suchmaschinen immer zugelassen',
	'home.f.search.body':
		'Googlebot & Co. werden per Reverse-DNS verifiziert und kommen immer durch, egal was Ihre anderen Regeln sagen. Ihr SEO ist kein Experiment.',
	'home.f.search.fact': 'Googlebot, Bingbot, Applebot + {n} weitere',
	'home.f.failopen.title': 'Fail-open als Prinzip',
	'home.f.failopen.body':
		'Keine Entscheidung rechtzeitig heißt: Die Anfrage geht durch. Ihre Website fällt nie wegen uns aus.',
	'home.f.failopen.fact': '25 ms harter Timeout, dann zulassen',
	'home.f.monitor.title': 'Erst überwachen, dann durchsetzen',
	'home.f.monitor.body':
		'Jede Regel startet im Überwachungsmodus und protokolliert, was sie getan hätte. Sie setzen mit Belegen durch, nicht auf Verdacht.',
	'home.f.monitor.fact': 'Standard für die ersten 7 Tage',
	'home.f.eu.title': 'In der EU gehostet, DSGVO-sauber',
	'home.f.eu.body':
		'Verarbeitung in der EU. IP-Adressen werden vor dem Speichern gekürzt, Rohdaten 30 Tage aufbewahrt. Nur Metadaten – nie Inhalte von Anfragen.',
	'home.f.eu.fact': 'Hetzner DE/FI · IPs nach 7 T. gekürzt',
	'home.v.block': 'blockieren',
	'home.v.allow': 'zulassen',
	'home.v.rdns': 'per rDNS verifiziert',
	'home.v.toAllow': '→ zulassen',
	'home.v.wouldHave': 'hätte blockiert · 1,2k',
	'home.v.after7': 'nach 7 Tagen',
	'home.whoShowsUp': 'Wer vorbeikommt',
	'home.legend': 'Farben nach Zweck des Crawlers',
	'home.legendTraining': 'Training',
	'home.legendSearch': 'Suche',
	'home.legendAgent': 'Agent',
	'home.botStats': '{families} Familien · {search} verifizierte Suchmaschinen · {raw} Roh-Tools',
	'home.browse': 'Zum Verzeichnis',
	'home.tableNote':
		'Die Betreiber-Tabelle ist versioniert, wird täglich aktualisiert und ist Open Source.',
	'home.pricing': 'Preise',
	'home.mostTeams': 'Am beliebtesten',
	'home.tag.Free': 'Für Nebenprojekte',
	'home.tag.Starter': 'Für Solo-Gründer',
	'home.tag.Growth': 'Für wachsende SaaS-Teams',
	'home.tag.Scale': 'Für größere KMU und Agenturen',
	'home.seeDetails': 'Details ansehen',
	'home.fullPricing': 'Alle Preise & Vergleich',
	'home.questions': 'Fragen',
	'home.honestQ': 'Hält das jeden Scraper auf?',
	'home.honestA':
		'Nein. Ein entschlossener Scraper mit Residential Proxies und echtem Browser kommt weiterhin durch. Fencepost erkennt die große Mehrheit, die sich nie so viel Mühe macht, lässt den Rest echte Zeit und Aufwand kosten und protokolliert genau, wer was getan hat – und genau das brauchen Sie, um zu handeln.',
	'home.allQuestions': 'Alle Fragen',
	'home.ctaTitle': 'Sehen Sie noch heute, wer Sie crawlt.',
	'home.ctaBody':
		'Im Überwachungsmodus installiert, solange der Kaffee durchläuft. Das Dashboard füllt sich innerhalb von Minuten.',

	'pricing.title': 'Preise – Fencepost',
	'pricing.description':
		'Fencepost-Preise: kostenloses Überwachen und Blockieren bekannter Crawler, kostenpflichtige Tarife ab 19 €/Monat. Mehrverbrauch nach Nutzung mit selbst gesetztem Ausgabenlimit, 14 Tage Growth zum Testen, ohne Kreditkarte.',
	'pricing.h1': 'Preise',
	'pricing.sub':
		'Sie zahlen für Entscheidungen – eine klassifizierte Anfrage ist eine Entscheidung. Jeder Tarif enthält die vollständige Betreiber-Tabelle und die Fail-open-Middleware.',
	'pricing.plans': 'Tarife',
	'pricing.compare': 'Funktionsvergleich',
	'pricing.everything': 'Alles im Überblick, je Tarif',
	'pricing.feature': 'Funktion',
	'pricing.yes': 'enthalten',
	'pricing.no': 'nicht enthalten',
	'pricing.faq': 'Häufige Fragen',
	'pricing.cta':
		'Starten Sie im Überwachungsmodus im kostenlosen Tarif – sehen Sie Ihren eigenen Traffic, bevor Sie irgendetwas entscheiden.'
};
