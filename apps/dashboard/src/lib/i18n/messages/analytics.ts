import type { Translation } from '../types';

/** Analytics check screen and src/lib/api/export.ts helpers. */
export const en = {
	'ac.title': 'Analytics check',
	'ac.exportCsv': 'Export CSV',
	'ac.loading': 'loading…',
	'ac.demo': "Demo data: connect the control plane to see this site's real traffic.",
	'ac.requests': 'Requests (GET)',
	'ac.human': 'Human',
	'ac.automatedShare': 'Automated share',
	'ac.overstates': 'Naive count overstates people by',
	'ac.meansTitle': 'What this means for your analytics',
	'ac.logsStrong': 'Server logs and request counters',
	'ac.logs': 'count every request, so the full automated share above inflates them.',
	'ac.jsStrong': 'JavaScript analytics (GA4, Plausible)',
	'ac.js1':
		'only see visitors that run their tag, and they already drop bots on known lists. Most crawlers never run JavaScript, so for these tools the share above is an',
	'ac.upperBound': 'upper bound',
	'ac.js2':
		'. What still gets through is automation that runs a real browser (headless Chrome and similar), which is exactly what those filters miss and what Fencepost scores.',
	'ac.compare1': 'To compare, export the CSV and put its',
	'ac.compare2': 'next to your pageviews per page and day (GA4 Data API:',
	'ac.compare3': '; Plausible Stats API:',
	'ac.compare4':
		'). Fencepost groups by route pattern, so sum your pages into the same patterns first.',
	'ac.hint':
		'Counts are real requests (sampled allows are weighted back up). Only GET requests are counted, the closest server-side match to a pageview. Nothing is ever sent to your analytics tools.',
	'ac.route': 'Route',
	'ac.colRequests': 'Requests',
	'ac.colHuman': 'Human',
	'ac.colAutomated': 'Automated',
	'ac.colShare': 'Automated share',
	'ac.colOverstated': 'Overstated by',
	'ac.colOverstatedTitle': 'How much a bot-blind count overstates human visits',
	'ac.colBlocked': 'Blocked',
	'ac.colBlockedTitle': 'Automated requests Fencepost blocked',
	'ac.colTop': 'Top automated',
	'ac.noTraffic': 'No traffic in this range.',
	'ac.allAutomated': 'all automated',
	'ac.noRequests': 'No requests in this range yet.',
	'ac.everyAutomated': 'Every request in this range was automated.',
	'ac.headline':
		'{pct} of requests were automated. A count that cannot tell bots apart (server logs, request counters) overstates human visits by {over}.'
};

export const de: Translation<typeof en> = {
	'ac.title': 'Analytics-Check',
	'ac.exportCsv': 'CSV exportieren',
	'ac.loading': 'wird geladen …',
	'ac.demo':
		'Demodaten: Verbinden Sie die Control Plane, um den echten Traffic dieser Website zu sehen.',
	'ac.requests': 'Anfragen (GET)',
	'ac.human': 'Menschen',
	'ac.automatedShare': 'Automatisierter Anteil',
	'ac.overstates': 'Naive Zählung überschätzt Besucher um',
	'ac.meansTitle': 'Was das für Ihre Analytics bedeutet',
	'ac.logsStrong': 'Server-Logs und Anfragezähler',
	'ac.logs': 'zählen jede Anfrage – der gesamte automatisierte Anteil oben bläht sie also auf.',
	'ac.jsStrong': 'JavaScript-Analytics (GA4, Plausible)',
	'ac.js1':
		'sehen nur Besucher, die ihr Tag ausführen, und filtern bekannte Bots bereits heraus. Die meisten Crawler führen nie JavaScript aus; für diese Tools ist der Anteil oben daher eine',
	'ac.upperBound': 'Obergrenze',
	'ac.js2':
		'. Durch kommt weiterhin Automatisierung mit echtem Browser (Headless Chrome und Ähnliches) – genau das, was diese Filter übersehen und was Fencepost bewertet.',
	'ac.compare1': 'Zum Vergleich exportieren Sie die CSV und stellen deren Spalte',
	'ac.compare2': 'Ihren Seitenaufrufen je Seite und Tag gegenüber (GA4 Data API:',
	'ac.compare3': '; Plausible Stats API:',
	'ac.compare4':
		'). Fencepost gruppiert nach Routenmuster – fassen Sie Ihre Seiten also zuerst in dieselben Muster zusammen.',
	'ac.hint':
		'Die Zahlen sind echte Anfragen (Stichproben zugelassener Anfragen werden hochgerechnet). Gezählt werden nur GET-Anfragen, das serverseitige Gegenstück zu einem Seitenaufruf. An Ihre Analytics-Tools wird nie etwas gesendet.',
	'ac.route': 'Route',
	'ac.colRequests': 'Anfragen',
	'ac.colHuman': 'Menschen',
	'ac.colAutomated': 'Automatisiert',
	'ac.colShare': 'Automatisierter Anteil',
	'ac.colOverstated': 'Überschätzt um',
	'ac.colOverstatedTitle': 'Wie stark eine bot-blinde Zählung menschliche Besuche überschätzt',
	'ac.colBlocked': 'Blockiert',
	'ac.colBlockedTitle': 'Von Fencepost blockierte automatisierte Anfragen',
	'ac.colTop': 'Top automatisiert',
	'ac.noTraffic': 'Kein Traffic in diesem Zeitraum.',
	'ac.allAutomated': 'alles automatisiert',
	'ac.noRequests': 'In diesem Zeitraum noch keine Anfragen.',
	'ac.everyAutomated': 'Jede Anfrage in diesem Zeitraum war automatisiert.',
	'ac.headline':
		'{pct} der Anfragen waren automatisiert. Eine Zählung, die Bots nicht unterscheiden kann (Server-Logs, Anfragezähler), überschätzt menschliche Besuche um {over}.'
};
