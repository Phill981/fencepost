import type { Translation } from '../types';

/** /crawlers (the operator table) and src/lib/marketing/bots-data.ts. */
export const en = {
	'crawl.purpose.training': 'training',
	'crawl.purpose.search': 'search',
	'crawl.purpose.agent': 'agent',
	'crawl.explain.training':
		'Collects your pages to train foundation models. Blocking it has no effect on your search ranking or your traffic — the model simply trains without your content.',
	'crawl.explain.search':
		'Fetches pages to answer user questions, usually with a citation. Blocking it removes you from those answers; allowing it can send you readers.',
	'crawl.explain.agent':
		'Acts for one user or script at request time — browsing assistants, scrapers, HTTP libraries. Volume is low per user but adds up, and intent varies.',
	'crawl.verify.rdns': 'reverse DNS',
	'crawl.verify.ip': 'published IP ranges',
	'crawl.verify.wba': 'Web Bot Auth signature',
	'crawl.verify.none': 'user-agent string only (spoofable)',
	'crawl.title':
		'AI bot directory: every AI crawler, its operator and how to verify it — Fencepost',
	'crawl.description':
		'Every AI crawler family Fencepost identifies: operator, user-agent token, purpose, and how its identity is verified. Versioned, refreshed daily, open source.',
	'crawl.h1': 'The AI bot directory',
	'crawl.sub':
		'Every request to your site is classified against this table — {families} AI crawler families, {search} verified search engines and {raw} raw tools. It is versioned, refreshed daily, and open source.',
	'crawl.version': 'table version {v}',
	'crawl.legend': 'What each purpose means',
	'crawl.placeholder': 'Filter by name, operator, UA token or purpose…',
	'crawl.filter': 'Filter crawler families',
	'crawl.count': '{n} of {total} families',
	'crawl.noMatch': 'No family matches “{q}”.',
	'crawl.uaToken': 'UA token',
	'crawl.verifiedBy': 'Verified by',
	'crawl.docs': 'Operator documentation',
	'crawl.searchTitle': 'Verified search engines',
	'crawl.searchSub':
		'Always allowed, whatever your rules say — their identity is checked by reverse DNS or published IP ranges, so an impostor claiming to be one is caught.',
	'crawl.rawTitle': 'Raw tools',
	'crawl.rawSub':
		'HTTP libraries and scraping frameworks that announce themselves. No verification exists — the UA string is all there is — which is exactly why monitor mode and the behavioural layer handle them per route rather than by name alone.'
};

export const de: Translation<typeof en> = {
	'crawl.purpose.training': 'Training',
	'crawl.purpose.search': 'Suche',
	'crawl.purpose.agent': 'Agent',
	'crawl.explain.training':
		'Sammelt Ihre Seiten, um Foundation-Modelle zu trainieren. Blockieren wirkt sich weder auf Ihr Suchranking noch auf Ihren Traffic aus – das Modell trainiert einfach ohne Ihre Inhalte.',
	'crawl.explain.search':
		'Ruft Seiten ab, um Fragen von Nutzern zu beantworten, meist mit Quellenangabe. Blockieren entfernt Sie aus diesen Antworten; Zulassen kann Ihnen Leser bringen.',
	'crawl.explain.agent':
		'Handelt zum Zeitpunkt der Anfrage für einen Nutzer oder ein Skript – Browser-Assistenten, Scraper, HTTP-Bibliotheken. Pro Nutzer wenig Volumen, das sich aber summiert; die Absicht ist unterschiedlich.',
	'crawl.verify.rdns': 'Reverse-DNS',
	'crawl.verify.ip': 'veröffentlichte IP-Bereiche',
	'crawl.verify.wba': 'Web-Bot-Auth-Signatur',
	'crawl.verify.none': 'nur User-Agent-String (fälschbar)',
	'crawl.title':
		'KI-Bot-Verzeichnis: jeder KI-Crawler, sein Betreiber und seine Verifizierung – Fencepost',
	'crawl.description':
		'Jede KI-Crawler-Familie, die Fencepost erkennt: Betreiber, User-Agent-Token, Zweck und wie ihre Identität verifiziert wird. Versioniert, täglich aktualisiert, Open Source.',
	'crawl.h1': 'Das KI-Bot-Verzeichnis',
	'crawl.sub':
		'Jede Anfrage an Ihre Website wird anhand dieser Tabelle klassifiziert – {families} KI-Crawler-Familien, {search} verifizierte Suchmaschinen und {raw} Roh-Tools. Sie ist versioniert, wird täglich aktualisiert und ist Open Source.',
	'crawl.version': 'Tabellenversion {v}',
	'crawl.legend': 'Was die einzelnen Zwecke bedeuten',
	'crawl.placeholder': 'Nach Name, Betreiber, UA-Token oder Zweck filtern …',
	'crawl.filter': 'Crawler-Familien filtern',
	'crawl.count': '{n} von {total} Familien',
	'crawl.noMatch': 'Keine Familie passt zu „{q}“.',
	'crawl.uaToken': 'UA-Token',
	'crawl.verifiedBy': 'Verifiziert per',
	'crawl.docs': 'Dokumentation des Betreibers',
	'crawl.searchTitle': 'Verifizierte Suchmaschinen',
	'crawl.searchSub':
		'Immer zugelassen, egal was Ihre Regeln sagen – ihre Identität wird per Reverse-DNS oder veröffentlichten IP-Bereichen geprüft, ein Hochstapler fliegt also auf.',
	'crawl.rawTitle': 'Roh-Tools',
	'crawl.rawSub':
		'HTTP-Bibliotheken und Scraping-Frameworks, die sich zu erkennen geben. Eine Verifizierung gibt es nicht – der UA-String ist alles –, genau deshalb behandeln Überwachungsmodus und Verhaltensanalyse sie je Route statt nur nach Namen.'
};
