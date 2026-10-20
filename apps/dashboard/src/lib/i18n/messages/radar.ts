import type { Translation } from '../types';

/** /radar — the free Scraper Radar (robots.txt + llms.txt against the catalog). */
export const en = {
	'radar.title': 'Scraper Radar — what your robots.txt says to AI crawlers · Fencepost',
	'radar.description':
		'Free: enter a domain and see which of {n} AI crawlers its robots.txt allows, blocks or never mentions, whether it publishes an llms.txt, and how each crawler can be verified.',
	'radar.eyebrow': 'Free tool · no sign-up',
	'radar.h1': 'Scraper Radar',
	'radar.sub':
		'Enter a domain. Fencepost reads its robots.txt and llms.txt and checks them against all {n} AI crawler families of the operator table: who is allowed, who is blocked, who is never mentioned.',
	'radar.label': 'Domain',
	'radar.placeholder': 'example.com',
	'radar.submit': 'Scan',
	'radar.scanning': 'Reading robots.txt and llms.txt…',
	'radar.knowTitle': 'What this tool can know',
	'radar.know1': 'What the site’s robots.txt asks of each crawler in the operator table.',
	'radar.know2': 'Whether the site publishes an llms.txt.',
	'radar.know3': 'How each crawler’s identity can be verified, from the operator table.',
	'radar.cannotTitle': 'What it cannot know',
	'radar.cannot1':
		'Which bots actually visit the site, how often, or whether they obey: that is only in the site’s own request logs.',
	'radar.cannot2':
		'Whether a request claiming to be GPTBot really is GPTBot: that needs the source IP of each request.',
	'radar.cannot3': 'Rules that apply only below the root (they show as “partial”).',
	'radar.verdictTitle': 'Verdict for {domain}',
	'radar.verdictAllowed': {
		one: '{count} AI crawler allowed',
		other: '{count} AI crawlers allowed'
	},
	'radar.verdictBlocked': { one: '{count} blocked', other: '{count} blocked' },
	'radar.verdictPartial': { one: '{count} partly blocked', other: '{count} partly blocked' },
	'radar.verdictUnmentioned': {
		one: '{count} AI crawler not mentioned',
		other: '{count} AI crawlers not mentioned'
	},
	'radar.llmsPresent': 'llms.txt published',
	'radar.llmsMissing': 'llms.txt missing',
	'radar.robotsMissing':
		'No robots.txt: every crawler may fetch everything, so every family counts as allowed and not mentioned.',
	'radar.robotsBad':
		'The robots.txt could not be read ({reason}), so nothing below was evaluated against it.',
	'radar.reason.not_text': 'the address answers with an HTML page',
	'radar.reason.too_large': 'larger than 256 KB',
	'radar.reason.unreachable': 'the site did not answer within 5 seconds',
	'radar.reason.error': 'unexpected answer',
	'radar.wildcard': 'Crawlers not named fall under the “User-agent: *” group: {status}.',
	'radar.highlight': '{name} {status}',
	'radar.searchWarn': {
		one: '{count} verified search engine is blocked as well — that removes the site from that search engine.',
		other:
			'{count} verified search engines are blocked as well — that removes the site from those search engines.'
	},
	'radar.status.allowed': 'allowed',
	'radar.status.blocked': 'blocked',
	'radar.status.partial': 'partly blocked',
	'radar.notMentioned': 'not mentioned',
	'radar.tableTitle': 'Every AI crawler family',
	'radar.filterAll': 'All',
	'radar.filterLabel': 'Show',
	'radar.col.crawler': 'Crawler',
	'radar.col.purpose': 'Purpose',
	'radar.col.robots': 'robots.txt says',
	'radar.col.named': 'Named?',
	'radar.col.verify': 'Can be verified by',
	'radar.named': 'named',
	'radar.inherited': 'via *',
	'radar.share': 'Share this result',
	'radar.shareCopied': 'Link copied',
	'radar.checked': 'Checked {time} · operator table {v}',
	'radar.cached': 'from the last 10 minutes',
	'radar.files': 'Files read',
	'radar.file.ok': 'read',
	'radar.file.missing': 'not found',
	'radar.file.not_text': 'HTML page, not a text file',
	'radar.file.too_large': 'over 256 KB',
	'radar.file.unreachable': 'no answer',
	'radar.file.error': 'unexpected answer',
	'radar.ctaTitle': 'See what actually crawls you',
	'radar.ctaBody':
		'robots.txt is what you ask for. The middleware shows what really arrives — every request by family, verified or not — in monitor mode, without blocking anything, from your next deploy on.',
	'radar.ctaInstall': 'Install in monitor mode',
	'radar.ctaDirectory': 'Browse the bot directory',
	'radar.err.invalid': 'That does not look like a public domain name.',
	'radar.err.not_public':
		'That domain points at a private or reserved address, so it is not scanned.',
	'radar.err.unresolvable': 'That domain does not resolve.',
	'radar.err.rate': 'Too many scans from your network. Try again in a few minutes.',
	'radar.err.unavailable':
		'The radar needs the Fencepost control plane, which is not reachable from this page right now.',
	'radar.err.generic': 'The scan did not complete. Try again.',
	'radar.privacy':
		'The domain you enter is sent to the Fencepost control plane, which fetches the two public files and keeps the result in memory for 10 minutes. Nothing is stored.'
};

export const de: Translation<typeof en> = {
	'radar.title': 'Scraper-Radar – was Ihre robots.txt KI-Crawlern sagt · Fencepost',
	'radar.description':
		'Kostenlos: Domain eingeben und sehen, welche von {n} KI-Crawlern die robots.txt zulässt, blockiert oder nie erwähnt, ob es eine llms.txt gibt und wie sich jeder Crawler verifizieren lässt.',
	'radar.eyebrow': 'Kostenloses Werkzeug · ohne Anmeldung',
	'radar.h1': 'Scraper-Radar',
	'radar.sub':
		'Domain eingeben. Fencepost liest robots.txt und llms.txt und prüft sie gegen alle {n} KI-Crawler-Familien der Betreiber-Tabelle: wer zugelassen ist, wer blockiert, wer nie erwähnt wird.',
	'radar.label': 'Domain',
	'radar.placeholder': 'beispiel.at',
	'radar.submit': 'Prüfen',
	'radar.scanning': 'robots.txt und llms.txt werden gelesen …',
	'radar.knowTitle': 'Was dieses Werkzeug wissen kann',
	'radar.know1': 'Was die robots.txt der Website von jedem Crawler der Betreiber-Tabelle verlangt.',
	'radar.know2': 'Ob die Website eine llms.txt veröffentlicht.',
	'radar.know3':
		'Wie sich die Identität jedes Crawlers verifizieren lässt, laut Betreiber-Tabelle.',
	'radar.cannotTitle': 'Was es nicht wissen kann',
	'radar.cannot1':
		'Welche Bots die Website tatsächlich besuchen, wie oft und ob sie sich daran halten: Das steht nur in den eigenen Anfrage-Logs der Website.',
	'radar.cannot2':
		'Ob eine Anfrage, die sich als GPTBot ausgibt, wirklich GPTBot ist: Dafür braucht es die Quell-IP jeder Anfrage.',
	'radar.cannot3':
		'Regeln, die nur unterhalb der Startseite gelten (sie erscheinen als „teilweise“).',
	'radar.verdictTitle': 'Ergebnis für {domain}',
	'radar.verdictAllowed': {
		one: '{count} KI-Crawler zugelassen',
		other: '{count} KI-Crawler zugelassen'
	},
	'radar.verdictBlocked': { one: '{count} blockiert', other: '{count} blockiert' },
	'radar.verdictPartial': {
		one: '{count} teilweise blockiert',
		other: '{count} teilweise blockiert'
	},
	'radar.verdictUnmentioned': {
		one: '{count} KI-Crawler nicht erwähnt',
		other: '{count} KI-Crawler nicht erwähnt'
	},
	'radar.llmsPresent': 'llms.txt vorhanden',
	'radar.llmsMissing': 'llms.txt fehlt',
	'radar.robotsMissing':
		'Keine robots.txt: Jeder Crawler darf alles abrufen, daher gilt jede Familie als zugelassen und nicht erwähnt.',
	'radar.robotsBad':
		'Die robots.txt konnte nicht gelesen werden ({reason}), daher wurde unten nichts dagegen geprüft.',
	'radar.reason.not_text': 'die Adresse liefert eine HTML-Seite',
	'radar.reason.too_large': 'größer als 256 KB',
	'radar.reason.unreachable': 'die Website hat nicht innerhalb von 5 Sekunden geantwortet',
	'radar.reason.error': 'unerwartete Antwort',
	'radar.wildcard': 'Nicht genannte Crawler fallen unter die Gruppe „User-agent: *“: {status}.',
	'radar.highlight': '{name} {status}',
	'radar.searchWarn': {
		one: '{count} verifizierte Suchmaschine ist ebenfalls blockiert – damit verschwindet die Website aus dieser Suchmaschine.',
		other:
			'{count} verifizierte Suchmaschinen sind ebenfalls blockiert – damit verschwindet die Website aus diesen Suchmaschinen.'
	},
	'radar.status.allowed': 'zugelassen',
	'radar.status.blocked': 'blockiert',
	'radar.status.partial': 'teilweise blockiert',
	'radar.notMentioned': 'nicht erwähnt',
	'radar.tableTitle': 'Jede KI-Crawler-Familie',
	'radar.filterAll': 'Alle',
	'radar.filterLabel': 'Anzeigen',
	'radar.col.crawler': 'Crawler',
	'radar.col.purpose': 'Zweck',
	'radar.col.robots': 'robots.txt sagt',
	'radar.col.named': 'Genannt?',
	'radar.col.verify': 'Verifizierbar per',
	'radar.named': 'genannt',
	'radar.inherited': 'über *',
	'radar.share': 'Ergebnis teilen',
	'radar.shareCopied': 'Link kopiert',
	'radar.checked': 'Geprüft {time} · Betreiber-Tabelle {v}',
	'radar.cached': 'aus den letzten 10 Minuten',
	'radar.files': 'Gelesene Dateien',
	'radar.file.ok': 'gelesen',
	'radar.file.missing': 'nicht gefunden',
	'radar.file.not_text': 'HTML-Seite, keine Textdatei',
	'radar.file.too_large': 'über 256 KB',
	'radar.file.unreachable': 'keine Antwort',
	'radar.file.error': 'unerwartete Antwort',
	'radar.ctaTitle': 'Sehen, wer Sie wirklich crawlt',
	'radar.ctaBody':
		'Die robots.txt ist Ihre Bitte. Die Middleware zeigt, was wirklich ankommt – jede Anfrage nach Familie, verifiziert oder nicht – im Überwachungsmodus, ohne etwas zu blockieren, ab Ihrem nächsten Deploy.',
	'radar.ctaInstall': 'Im Überwachungsmodus installieren',
	'radar.ctaDirectory': 'Zum Bot-Verzeichnis',
	'radar.err.invalid': 'Das sieht nicht nach einem öffentlichen Domainnamen aus.',
	'radar.err.not_public':
		'Diese Domain zeigt auf eine private oder reservierte Adresse und wird daher nicht geprüft.',
	'radar.err.unresolvable': 'Diese Domain lässt sich nicht auflösen.',
	'radar.err.rate':
		'Zu viele Prüfungen aus Ihrem Netzwerk. Versuchen Sie es in ein paar Minuten erneut.',
	'radar.err.unavailable':
		'Der Radar braucht die Fencepost-Control-Plane, die von dieser Seite aus gerade nicht erreichbar ist.',
	'radar.err.generic': 'Die Prüfung wurde nicht abgeschlossen. Bitte erneut versuchen.',
	'radar.privacy':
		'Die eingegebene Domain geht an die Fencepost-Control-Plane, die die beiden öffentlichen Dateien abruft und das Ergebnis 10 Minuten im Speicher hält. Gespeichert wird nichts.'
};
