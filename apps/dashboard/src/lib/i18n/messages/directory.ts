import type { Translation } from '../types';

/** The public bot directory: /bots/<slug>, one page per catalog family. */
export const en = {
	'dir.eyebrow': 'Bot directory · {operator}',
	'dir.title': '{name} — AI crawler by {operator} · Fencepost bot directory',
	'dir.description':
		'{name} ({operator}, {purpose}): user-agent token, how its identity is verified, what robots.txt can ask of it, and what Fencepost does with it by default.',
	'dir.ogTitle': '{name} by {operator}',
	'dir.allFamilies': 'All crawler families',
	'dir.factsTitle': 'Facts from the operator table',
	'dir.operator': 'Operator',
	'dir.purpose': 'Purpose',
	'dir.uaTokens': 'User-agent token',
	'dir.verify': 'Verified by',
	'dir.verifyNone':
		'Nothing to verify against: the operator publishes no IP ranges, no reverse-DNS suffix and no Web Bot Auth key. Any client can claim this name, so Fencepost scores behaviour and network signals instead of trusting the string.',
	'dir.verifyIp':
		'The operator publishes IP ranges. A request with this token from inside them is verified (score 90); from outside them it is an impersonator.',
	'dir.verifyRdns':
		'Forward-confirmed reverse DNS: the source IP must resolve to {suffixes} and back to the same address.',
	'dir.verifyWba':
		'Web Bot Auth: requests carry an RFC 9421 HTTP Message Signature made with an Ed25519 key published at {origins}. A valid signature verifies the operator whatever the source IP.',
	'dir.ranges': 'Published IP ranges',
	'dir.rangesCountLabel': { one: '{count} prefix', other: '{count} prefixes' },
	'dir.rangesSource': 'Snapshot of the ranges the operator publishes at {url}, table version {v}.',
	'dir.rangesNone': 'The operator publishes no IP ranges.',
	'dir.rangesShow': 'Show the prefixes',
	'dir.robotsToken': 'robots.txt token',
	'dir.robotsOnly':
		'This token exists only in robots.txt. No fetcher sends it as a user-agent: the traffic arrives under the operator’s other crawlers, and the token is how you opt out of this use of it.',
	'dir.honours': 'Honours robots.txt?',
	'dir.honoursBody':
		'The operator table does not record whether a crawler follows robots.txt; the operator’s own documentation is the source for that. robots.txt is a request either way — enforcement happens in your middleware.',
	'dir.docs': 'Operator documentation',
	'dir.docsNone': 'The operator has published no documentation for this crawler.',
	'dir.version': 'Operator table version {v}',
	'dir.firstSeen': 'In the operator table',
	'dir.firstSeenBody':
		'The table is versioned per day and carries no first-seen dates; the changelog lists when an entry or its ranges changed.',
	'dir.defaultTitle': 'What Fencepost does with {name} by default',
	'dir.defaultMode':
		'Every new site spends its first 7 days in monitor mode: the verdict is recorded, nothing is enforced. The default policy below applies when you flip a route to enforce; you can change it per family group, per route and per family.',
	'dir.default.block': 'Block',
	'dir.default.limit': 'Rate-limit',
	'dir.default.allow': 'Allow',
	'dir.defaultWhy.training':
		'Training crawlers are blocked by default: they collect your pages for model training and send no visitor back. Blocking them does not affect your search ranking.',
	'dir.defaultWhy.search':
		'AI search crawlers are rate-limited by default: they fetch pages to answer questions, usually with a citation, so a limit keeps you in those answers without letting one crawler saturate your origin.',
	'dir.defaultWhy.agent':
		'Agents are allowed by default: they act for one user at request time, and the behavioural layer still scores every request.',
	'dir.defaultEngine':
		'{name} is also a verified search engine: when its identity checks out, it is always allowed, whatever your rules say. Only an impostor using the name is treated as unverified automation.',
	'dir.askTitle': 'What robots.txt can ask',
	'dir.askBody':
		'A polite crawler reads these lines and stays away. Nothing enforces them; the Scraper Radar shows what your current robots.txt says to every family.',
	'dir.enforceTitle': 'What the middleware enforces',
	'dir.enforceBody':
		'One middleware line puts the same policy in front of every route, with the identity checks above applied to every request. Start in monitor mode and watch what {name} does on your site before you enforce.',
	'dir.copy': 'Copy',
	'dir.copied': 'Copied',
	'dir.also': 'Also from {operator}',
	'dir.radarCta': 'Check what your robots.txt says to {name}',
	'dir.installCta': 'Install in monitor mode',
	'dir.notFound': 'No crawler family with that name',
	'dir.notFoundBody': 'The directory lists every family of the operator table.',
	'dir.catalogNote':
		'Everything on this page comes from the versioned operator table (packages/bots/bots.json) and the shipped default policy. Nothing here is a measurement of this crawler’s traffic.'
};

export const de: Translation<typeof en> = {
	'dir.eyebrow': 'Bot-Verzeichnis · {operator}',
	'dir.title': '{name} – KI-Crawler von {operator} · Fencepost Bot-Verzeichnis',
	'dir.description':
		'{name} ({operator}, {purpose}): User-Agent-Token, wie die Identität verifiziert wird, was robots.txt verlangen kann und was Fencepost standardmäßig damit macht.',
	'dir.ogTitle': '{name} von {operator}',
	'dir.allFamilies': 'Alle Crawler-Familien',
	'dir.factsTitle': 'Fakten aus der Betreiber-Tabelle',
	'dir.operator': 'Betreiber',
	'dir.purpose': 'Zweck',
	'dir.uaTokens': 'User-Agent-Token',
	'dir.verify': 'Verifiziert per',
	'dir.verifyNone':
		'Nichts zum Gegenprüfen: Der Betreiber veröffentlicht weder IP-Bereiche noch ein Reverse-DNS-Suffix noch einen Web-Bot-Auth-Schlüssel. Jeder Client kann diesen Namen behaupten, deshalb bewertet Fencepost Verhalten und Netzwerksignale, statt dem String zu vertrauen.',
	'dir.verifyIp':
		'Der Betreiber veröffentlicht IP-Bereiche. Eine Anfrage mit diesem Token aus diesen Bereichen gilt als verifiziert (Score 90); von außerhalb ist sie ein Hochstapler.',
	'dir.verifyRdns':
		'Vorwärtsbestätigtes Reverse-DNS: Die Quell-IP muss auf {suffixes} auflösen und zurück auf dieselbe Adresse.',
	'dir.verifyWba':
		'Web Bot Auth: Anfragen tragen eine HTTP-Message-Signatur nach RFC 9421 mit einem Ed25519-Schlüssel, der unter {origins} veröffentlicht ist. Eine gültige Signatur verifiziert den Betreiber unabhängig von der Quell-IP.',
	'dir.ranges': 'Veröffentlichte IP-Bereiche',
	'dir.rangesCountLabel': { one: '{count} Präfix', other: '{count} Präfixe' },
	'dir.rangesSource':
		'Momentaufnahme der Bereiche, die der Betreiber unter {url} veröffentlicht, Tabellenversion {v}.',
	'dir.rangesNone': 'Der Betreiber veröffentlicht keine IP-Bereiche.',
	'dir.rangesShow': 'Präfixe anzeigen',
	'dir.robotsToken': 'robots.txt-Token',
	'dir.robotsOnly':
		'Dieses Token gibt es nur in der robots.txt. Kein Fetcher sendet es als User-Agent: Der Traffic kommt unter den anderen Crawlern des Betreibers an, und mit dem Token lehnen Sie diese Nutzung ab.',
	'dir.honours': 'Hält sich an robots.txt?',
	'dir.honoursBody':
		'Die Betreiber-Tabelle hält nicht fest, ob ein Crawler die robots.txt befolgt; die Quelle dafür ist die Dokumentation des Betreibers. robots.txt ist in jedem Fall eine Bitte – durchgesetzt wird in Ihrer Middleware.',
	'dir.docs': 'Dokumentation des Betreibers',
	'dir.docsNone': 'Der Betreiber hat für diesen Crawler keine Dokumentation veröffentlicht.',
	'dir.version': 'Betreiber-Tabelle Version {v}',
	'dir.firstSeen': 'In der Betreiber-Tabelle',
	'dir.firstSeenBody':
		'Die Tabelle ist pro Tag versioniert und enthält keine Erstsichtungsdaten; das Changelog zeigt, wann sich ein Eintrag oder seine Bereiche geändert haben.',
	'dir.defaultTitle': 'Was Fencepost standardmäßig mit {name} macht',
	'dir.defaultMode':
		'Jede neue Website verbringt ihre ersten 7 Tage im Überwachungsmodus: Die Entscheidung wird aufgezeichnet, nichts wird durchgesetzt. Die Standardrichtlinie unten gilt, sobald Sie eine Route auf Durchsetzen stellen; Sie können sie je Familiengruppe, je Route und je Familie ändern.',
	'dir.default.block': 'Blockieren',
	'dir.default.limit': 'Drosseln',
	'dir.default.allow': 'Zulassen',
	'dir.defaultWhy.training':
		'Trainings-Crawler werden standardmäßig blockiert: Sie sammeln Ihre Seiten für das Modelltraining und schicken keinen Besucher zurück. Blockieren wirkt sich nicht auf Ihr Suchranking aus.',
	'dir.defaultWhy.search':
		'KI-Such-Crawler werden standardmäßig gedrosselt: Sie rufen Seiten ab, um Fragen zu beantworten, meist mit Quellenangabe – ein Limit hält Sie in diesen Antworten, ohne dass ein Crawler Ihren Origin sättigt.',
	'dir.defaultWhy.agent':
		'Agenten werden standardmäßig zugelassen: Sie handeln zum Zeitpunkt der Anfrage für einen Nutzer, und die Verhaltensanalyse bewertet trotzdem jede Anfrage.',
	'dir.defaultEngine':
		'{name} ist zugleich eine verifizierte Suchmaschine: Stimmt die Identität, wird sie immer zugelassen, egal was Ihre Regeln sagen. Nur ein Hochstapler mit dem Namen wird als unverifizierte Automatisierung behandelt.',
	'dir.askTitle': 'Was robots.txt verlangen kann',
	'dir.askBody':
		'Ein höflicher Crawler liest diese Zeilen und bleibt fern. Erzwungen wird nichts; der Scraper-Radar zeigt, was Ihre aktuelle robots.txt jeder Familie sagt.',
	'dir.enforceTitle': 'Was die Middleware durchsetzt',
	'dir.enforceBody':
		'Eine Middleware-Zeile legt dieselbe Richtlinie vor jede Route, mit den Identitätsprüfungen von oben auf jeder Anfrage. Starten Sie im Überwachungsmodus und sehen Sie, was {name} auf Ihrer Website tut, bevor Sie durchsetzen.',
	'dir.copy': 'Kopieren',
	'dir.copied': 'Kopiert',
	'dir.also': 'Ebenfalls von {operator}',
	'dir.radarCta': 'Prüfen, was Ihre robots.txt {name} sagt',
	'dir.installCta': 'Im Überwachungsmodus installieren',
	'dir.notFound': 'Keine Crawler-Familie mit diesem Namen',
	'dir.notFoundBody': 'Das Verzeichnis führt jede Familie der Betreiber-Tabelle.',
	'dir.catalogNote':
		'Alles auf dieser Seite stammt aus der versionierten Betreiber-Tabelle (packages/bots/bots.json) und der ausgelieferten Standardrichtlinie. Nichts davon ist eine Messung des Traffics dieses Crawlers.'
};
