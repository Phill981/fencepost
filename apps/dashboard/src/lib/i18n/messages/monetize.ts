import type { Translation } from '../types';

/** Pay-per-crawl (beta) screen. */
export const en = {
	'ppc.title': 'Pay-per-crawl · beta',
	'ppc.setPrices': 'Set prices',
	'ppc.loading': 'loading…',
	'ppc.lede':
		'Make AI pay for your content: verified AI crawlers get an HTTP 402 with your price until they agree to pay it. Earnings shown are what would be billed.',
	'ppc.wouldBeBilled': 'Would be billed',
	'ppc.charged': 'Charged requests',
	'ppc.declined': 'Declined (HTTP 402)',
	'ppc.acceptRate': 'Accept rate',
	'ppc.monitorMore':
		'Monitor mode: {n} more requests would have been priced (≈ {revenue}). Switch those rules to enforce to start sending 402s.',
	'ppc.ledgerTitle': 'Ledger by crawler family',
	'ppc.noLedger':
		'No priced request in the selected range. Once a charge rule matches a verified AI crawler, its 402s and charged requests show up here.',
	'ppc.bannerLabel': 'Pay-per-crawl beta',
	'ppc.betaNote':
		'Pay-per-crawl is in beta: settlement is not live. Earnings shown are what would be billed — no money moves.',
	'ppc.missingTable':
		'The crawl_ledger table is missing in ClickHouse: apply infra/clickhouse/004_crawl_ledger.sql. Showing demo numbers.',
	'ppc.beta': 'beta',
	'ppc.notLive': 'Settlement is not live yet.',
	'ppc.demoData': 'demo data',
	'ppc.howTitle': 'How pay-per-crawl works',
	'ppc.how1a': 'A',
	'ppc.verified': 'verified',
	'ppc.how1b':
		'AI crawler (published IP range or Web Bot Auth signature) hits a route you price. It gets',
	'ppc.with': 'with',
	'ppc.how2a': 'It retries with',
	'ppc.how2b': 'at or above the price (or',
	'ppc.how2c': 'equal to it) and gets the page plus',
	'ppc.how3':
		'The request lands in the ledger below. Unverified or spoofed crawlers are never billed — they get your fallback action. Search engines are never charged.',
	'ppc.convention': 'Header convention: {convention}.',
	'ppc.colFamily': 'Family',
	'ppc.colOperator': 'Operator',
	'ppc.colIdentity': 'Identity',
	'ppc.colCharged': 'Charged',
	'ppc.colDeclined': 'Declined (402)',
	'ppc.colWouldCharge': 'Would charge',
	'ppc.colUnverified': 'Unverified',
	'ppc.colBilled': 'Would be billed',
	'ppc.unverified': 'unverified',
	'ppc.cannotBill': 'Cannot be billed: identity not verified',
	'ppc.monitorSuffix': '+{amount} monitor',
	'ppc.ledgerHint1': 'Charged = verified crawler agreed to the price (',
	'ppc.ledgerHint2':
		') and got the page. Declined = got HTTP 402. Would charge = the rule is in monitor mode, nothing was changed. Amounts are what would be billed; nothing is settled.',
	'ppc.pricing': 'Pricing',
	'ppc.editInPolicies': 'Edit in Policies',
	'ppc.noRule1': 'No rule charges yet. In Policies, set an AI group (or a route) to',
	'ppc.noRule2': 'and give it a price per request.',
	'ppc.defaultPrice': 'Default price',
	'ppc.perRequest': '{price} / request',
	'ppc.fallback': 'Unverified traffic gets',
	'ppc.rule': 'Rule',
	'ppc.price': 'Price',
	'ppc.mode': 'Mode',
	'ppc.wouldCharge': 'would charge',
	'ppc.ruleDefault': 'Site default · {group}',
	'ppc.ruleFamily': 'Family {target}'
};

export const de: Translation<typeof en> = {
	'ppc.title': 'Pay-per-Crawl · Beta',
	'ppc.setPrices': 'Preise festlegen',
	'ppc.loading': 'wird geladen …',
	'ppc.lede':
		'Lassen Sie KI für Ihre Inhalte zahlen: Verifizierte KI-Crawler erhalten HTTP 402 mit Ihrem Preis, bis sie zustimmen, ihn zu zahlen. Die angezeigten Einnahmen sind das, was berechnet würde.',
	'ppc.wouldBeBilled': 'Würde berechnet',
	'ppc.charged': 'Berechnete Anfragen',
	'ppc.declined': 'Abgelehnt (HTTP 402)',
	'ppc.acceptRate': 'Annahmequote',
	'ppc.monitorMore':
		'Überwachungsmodus: {n} weitere Anfragen wären bepreist worden (≈ {revenue}). Stellen Sie diese Regeln auf Durchsetzen, um 402-Antworten zu senden.',
	'ppc.ledgerTitle': 'Abrechnungsjournal nach Crawler-Familie',
	'ppc.noLedger':
		'Im gewählten Zeitraum gab es keine bepreiste Anfrage. Sobald eine Berechnungsregel auf einen verifizierten KI-Crawler zutrifft, erscheinen seine 402-Antworten und berechneten Anfragen hier.',
	'ppc.bannerLabel': 'Pay-per-Crawl-Beta',
	'ppc.betaNote':
		'Pay-per-Crawl ist in der Beta: Es wird noch nicht abgerechnet. Die angezeigten Einnahmen sind das, was berechnet würde – es fließt kein Geld.',
	'ppc.missingTable':
		'Die Tabelle crawl_ledger fehlt in ClickHouse: Spielen Sie infra/clickhouse/004_crawl_ledger.sql ein. Es werden Demozahlen gezeigt.',
	'ppc.beta': 'Beta',
	'ppc.notLive': 'Die Abrechnung ist noch nicht live.',
	'ppc.demoData': 'Demodaten',
	'ppc.howTitle': 'So funktioniert Pay-per-Crawl',
	'ppc.how1a': 'Ein',
	'ppc.verified': 'verifizierter',
	'ppc.how1b':
		'KI-Crawler (veröffentlichter IP-Bereich oder Web-Bot-Auth-Signatur) ruft eine bepreiste Route auf. Er erhält',
	'ppc.with': 'mit',
	'ppc.how2a': 'Er versucht es erneut mit',
	'ppc.how2b': 'in Höhe des Preises oder darüber (oder',
	'ppc.how2c': 'genau in Höhe des Preises) und erhält die Seite plus',
	'ppc.how3':
		'Die Anfrage landet im Journal unten. Nicht verifizierte oder gefälschte Crawler werden nie abgerechnet – sie erhalten Ihre Ersatzaktion. Suchmaschinen werden nie berechnet.',
	'ppc.convention': 'Header-Konvention: {convention}.',
	'ppc.colFamily': 'Familie',
	'ppc.colOperator': 'Betreiber',
	'ppc.colIdentity': 'Identität',
	'ppc.colCharged': 'Berechnet',
	'ppc.colDeclined': 'Abgelehnt (402)',
	'ppc.colWouldCharge': 'Würde berechnen',
	'ppc.colUnverified': 'Nicht verifiziert',
	'ppc.colBilled': 'Würde berechnet',
	'ppc.unverified': 'nicht verifiziert',
	'ppc.cannotBill': 'Nicht abrechenbar: Identität nicht verifiziert',
	'ppc.monitorSuffix': '+{amount} Überwachung',
	'ppc.ledgerHint1': 'Berechnet = verifizierter Crawler hat dem Preis zugestimmt (',
	'ppc.ledgerHint2':
		') und die Seite erhalten. Abgelehnt = HTTP 402 erhalten. Würde berechnen = die Regel ist im Überwachungsmodus, nichts wurde geändert. Beträge sind das, was berechnet würde; nichts wird abgerechnet.',
	'ppc.pricing': 'Preise',
	'ppc.editInPolicies': 'Unter Richtlinien bearbeiten',
	'ppc.noRule1':
		'Noch keine Berechnungsregel. Setzen Sie unter Richtlinien eine KI-Gruppe (oder eine Route) auf',
	'ppc.noRule2': 'und geben Sie einen Preis pro Anfrage an.',
	'ppc.defaultPrice': 'Standardpreis',
	'ppc.perRequest': '{price} / Anfrage',
	'ppc.fallback': 'Nicht verifizierter Traffic erhält',
	'ppc.rule': 'Regel',
	'ppc.price': 'Preis',
	'ppc.mode': 'Modus',
	'ppc.wouldCharge': 'würde berechnen',
	'ppc.ruleDefault': 'Standardrichtlinie · {group}',
	'ppc.ruleFamily': 'Familie {target}'
};
