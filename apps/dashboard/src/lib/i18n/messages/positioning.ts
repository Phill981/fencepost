import type { Translation } from '../types';

/**
 * Go-to-market sections: the landing page's category framing, the two
 * audience pitches, the ecosystem block and the resources hub chrome.
 */
export const en = {
	'pos.categoryEyebrow': 'AI traffic governance & monetization',
	'pos.categoryTitle': 'Not a wall. A set of reactions.',
	'pos.categoryLead':
		'Blocking is one answer of six. Fencepost decides per bot family and per route whether to allow, rate-limit, serve from cache, slow down, block or charge — from one middleware line, without moving your DNS, with your data kept in the EU.',
	'pos.react.cache.title': 'Cache',
	'pos.react.cache.body':
		'Serve AI crawlers a cached copy so they stop hitting your origin and your database.',
	'pos.react.delay.title': 'Delay',
	'pos.react.delay.body':
		'Tarpit the scrapers that ignore every request to slow down, and limit the rest per family.',
	'pos.react.toll.title': 'Toll',
	'pos.react.toll.body':
		'Answer verified crawlers with 402 and a price per request — pay-per-crawl, in beta.',
	'pos.vsTitle': 'Against heavy enterprise WAFs',
	'pos.vs1': 'No DNS change and no proxy in front of your origin: a package and one line of code.',
	'pos.vs2': 'Granular per family and per route instead of one bot score for the whole site.',
	'pos.vs3': 'Fail-open by design: a Fencepost outage never takes your site down.',
	'pos.vs4': 'EU data region by default, metadata only, 30-day raw retention.',
	'pos.audTitle': 'Two teams, two reasons',
	'pos.audLead': 'The same middleware, read from two sides.',
	'pos.dev.eyebrow': 'For developers and CTOs',
	'pos.dev.title': 'Protect your ingress costs from aggressive LLM scrapers',
	'pos.dev.body':
		'Without DNS complexity or lock-in: one package in the framework you already run, monitor mode first, enforcement flipped in the dashboard, and the SDK fails open if we ever do not answer.',
	'pos.dev.p1': 'npm, PyPI, Go modules, RubyGems and Packagist',
	'pos.dev.p2': 'Minutes from your next deploy to the first named bot in the dashboard',
	'pos.dev.p3': '25 ms hard timeout, then the request passes',
	'pos.dev.cta': 'Install in monitor mode',
	'pos.ag.eyebrow': 'For agencies and publishers',
	'pos.ag.title': 'Clean GA4 data from AI noise — and sell it as a service',
	'pos.ag.body':
		'One portfolio across every client site, bot-free numbers next to GA4 and Plausible, and white-label bot-protection reports with your logo on them.',
	'pos.ag.p1': 'Portfolio view with mode, shares and alerts per client',
	'pos.ag.p2': 'White-label printable client reports',
	'pos.ag.p3': 'Human-traffic export and an opt-in analytics flag',
	'pos.ag.cta': 'The Agency Engine',
	'pos.toolsTitle': 'Free, before you install anything',
	'pos.tool.radar.title': 'Scraper Radar',
	'pos.tool.radar.body':
		'Type a domain and see which AI crawlers its robots.txt allows, blocks or never mentions.',
	'pos.tool.directory.title': 'Bot directory',
	'pos.tool.directory.body':
		'One page per AI crawler: operator, user-agent token, how to verify it, what robots.txt can ask.',
	'pos.tool.gdpr.title': 'GDPR-first',
	'pos.tool.gdpr.body':
		'Built in Austria. What is stored, where, for how long — and what is not built yet.',
	'pos.tool.resources.title': 'Guides',
	'pos.tool.resources.body':
		'Verifying AI crawlers, robots.txt versus enforcement, and bot-free GA4 and Plausible.',
	'pos.open': 'Open',
	'pos.eco.title': 'Runs where your code runs',
	'pos.eco.lead':
		'Seven integrations, one behaviour: the same fast path, the same fail-open rules, the same events. Each install line is the one in the docs.',
	'pos.eco.copy': 'Copy install command for {name}',
	'pos.eco.copied': 'Copied',
	'pos.eco.docs': 'Docs',
	'pos.eco.template': 'Template',
	'pos.eco.templatesTitle': 'Templates',
	'pos.eco.templatesBody':
		'The Next.js middleware, the Express/Node handler and the Cloudflare Worker are templates in the docs and in the repository (packages/sdk-node/templates). The repository is private for now, so there is no one-click deploy button: copy the template from the docs page.',
	'pos.eco.worker': 'No code change possible? The Worker sits in front of any origin.',
	'pos.res.title': 'Guides — Fencepost',
	'pos.res.description':
		'Practical guides on AI crawlers: how they identify themselves and how to verify them, why robots.txt is a request and enforcement a decision, and how to clean GA4 and Plausible from bot traffic.',
	'pos.res.eyebrow': 'Resources',
	'pos.res.h1': 'Guides',
	'pos.res.sub':
		'Written from how Fencepost works and what its docs say. No invented statistics: where something has not been measured, the guide says so.',
	'pos.res.read': 'Read the guide',
	'pos.res.minutes': '{count} min read',
	'pos.res.back': 'All guides',
	'pos.res.pageTitle': '{title} — Fencepost guides',
	'pos.res.onThisPage': 'On this page',
	'pos.res.next': 'Next guide',
	'pos.res.sources': 'Written from',
	'pos.res.updated': 'Updated {date}'
};

export const de: Translation<typeof en> = {
	'pos.categoryEyebrow': 'KI-Traffic-Steuerung & Monetarisierung',
	'pos.categoryTitle': 'Keine Mauer. Eine Auswahl an Reaktionen.',
	'pos.categoryLead':
		'Blockieren ist eine von sechs Antworten. Fencepost entscheidet je Bot-Familie und je Route, ob zugelassen, gedrosselt, aus dem Cache bedient, gebremst, blockiert oder kassiert wird – mit einer Middleware-Zeile, ohne DNS-Umzug, mit Ihren Daten in der EU.',
	'pos.react.cache.title': 'Cache',
	'pos.react.cache.body':
		'KI-Crawlern eine zwischengespeicherte Kopie liefern, damit sie Origin und Datenbank in Ruhe lassen.',
	'pos.react.delay.title': 'Bremsen',
	'pos.react.delay.body':
		'Scraper, die jede Bitte ignorieren, ausbremsen (Tarpit) und den Rest je Familie drosseln.',
	'pos.react.toll.title': 'Maut',
	'pos.react.toll.body':
		'Verifizierten Crawlern mit 402 und einem Preis je Anfrage antworten – Pay-per-Crawl, in der Beta.',
	'pos.vsTitle': 'Im Vergleich zu schweren Enterprise-WAFs',
	'pos.vs1': 'Keine DNS-Änderung und kein Proxy vor Ihrem Origin: ein Paket und eine Codezeile.',
	'pos.vs2': 'Fein je Familie und je Route statt eines Bot-Scores für die ganze Website.',
	'pos.vs3': 'Fail-open als Prinzip: Ein Ausfall von Fencepost legt Ihre Website nie lahm.',
	'pos.vs4': 'Standardmäßig EU-Datenregion, nur Metadaten, 30 Tage Rohdaten-Aufbewahrung.',
	'pos.audTitle': 'Zwei Teams, zwei Gründe',
	'pos.audLead': 'Dieselbe Middleware, von zwei Seiten gelesen.',
	'pos.dev.eyebrow': 'Für Entwickler und CTOs',
	'pos.dev.title': 'Schützen Sie Ihre Ingress-Kosten vor aggressiven LLM-Scrapern',
	'pos.dev.body':
		'Ohne DNS-Komplexität und ohne Lock-in: ein Paket im Framework, das Sie schon nutzen, zuerst der Überwachungsmodus, Durchsetzen per Schalter im Dashboard – und das SDK lässt durch, falls wir je nicht antworten.',
	'pos.dev.p1': 'npm, PyPI, Go-Module, RubyGems und Packagist',
	'pos.dev.p2': 'Minuten vom nächsten Deploy bis zum ersten Bot mit Namen im Dashboard',
	'pos.dev.p3': '25 ms hartes Zeitlimit, dann geht die Anfrage durch',
	'pos.dev.cta': 'Im Überwachungsmodus installieren',
	'pos.ag.eyebrow': 'Für Agenturen und Verlage',
	'pos.ag.title': 'GA4-Daten von KI-Rauschen befreien – und als Service verkaufen',
	'pos.ag.body':
		'Ein Portfolio über alle Kunden-Websites, botfreie Zahlen neben GA4 und Plausible und White-Label-Reports zum Bot-Schutz mit Ihrem Logo.',
	'pos.ag.p1': 'Portfolio-Ansicht mit Modus, Anteilen und Alarmen je Kunde',
	'pos.ag.p2': 'Druckbare White-Label-Kunden-Reports',
	'pos.ag.p3': 'Export des menschlichen Traffics und ein optionales Analytics-Flag',
	'pos.ag.cta': 'Die Agency Engine',
	'pos.toolsTitle': 'Kostenlos, bevor Sie etwas installieren',
	'pos.tool.radar.title': 'Scraper-Radar',
	'pos.tool.radar.body':
		'Domain eingeben und sehen, welche KI-Crawler die robots.txt zulässt, blockiert oder nie erwähnt.',
	'pos.tool.directory.title': 'Bot-Verzeichnis',
	'pos.tool.directory.body':
		'Eine Seite je KI-Crawler: Betreiber, User-Agent-Token, Verifizierung, was robots.txt verlangen kann.',
	'pos.tool.gdpr.title': 'DSGVO zuerst',
	'pos.tool.gdpr.body':
		'Entwickelt in Österreich. Was gespeichert wird, wo, wie lange – und was noch nicht gebaut ist.',
	'pos.tool.resources.title': 'Leitfäden',
	'pos.tool.resources.body':
		'KI-Crawler verifizieren, robots.txt gegen Durchsetzung, botfreies GA4 und Plausible.',
	'pos.open': 'Öffnen',
	'pos.eco.title': 'Läuft dort, wo Ihr Code läuft',
	'pos.eco.lead':
		'Sieben Integrationen, ein Verhalten: derselbe Fast-Path, dieselben Fail-open-Regeln, dieselben Ereignisse. Jede Installationszeile ist die aus der Doku.',
	'pos.eco.copy': 'Installationsbefehl für {name} kopieren',
	'pos.eco.copied': 'Kopiert',
	'pos.eco.docs': 'Doku',
	'pos.eco.template': 'Vorlage',
	'pos.eco.templatesTitle': 'Vorlagen',
	'pos.eco.templatesBody':
		'Die Next.js-Middleware, der Express/Node-Handler und der Cloudflare Worker sind Vorlagen in der Doku und im Repository (packages/sdk-node/templates). Das Repository ist vorerst privat, deshalb gibt es keinen Ein-Klick-Deploy-Button: Kopieren Sie die Vorlage von der Doku-Seite.',
	'pos.eco.worker': 'Keine Codeänderung möglich? Der Worker sitzt vor jedem beliebigen Origin.',
	'pos.res.title': 'Leitfäden – Fencepost',
	'pos.res.description':
		'Praktische Leitfäden zu KI-Crawlern: wie sie sich ausweisen und wie man sie verifiziert, warum robots.txt eine Bitte und Durchsetzung eine Entscheidung ist, und wie man GA4 und Plausible von Bot-Traffic bereinigt.',
	'pos.res.eyebrow': 'Ressourcen',
	'pos.res.h1': 'Leitfäden',
	'pos.res.sub':
		'Geschrieben aus der Funktionsweise von Fencepost und seiner Doku. Keine erfundenen Statistiken: Wo nichts gemessen wurde, sagt der Leitfaden das.',
	'pos.res.read': 'Leitfaden lesen',
	'pos.res.minutes': '{count} Min. Lesezeit',
	'pos.res.back': 'Alle Leitfäden',
	'pos.res.pageTitle': '{title} – Fencepost-Leitfäden',
	'pos.res.onThisPage': 'Auf dieser Seite',
	'pos.res.next': 'Nächster Leitfaden',
	'pos.res.sources': 'Geschrieben aus',
	'pos.res.updated': 'Aktualisiert am {date}'
};
