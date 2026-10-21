import type { PageText } from './text';
import {
	EVENTS_HEAD,
	EVENTS_INTRO,
	IP_REDUCED,
	PPC_402,
	PPC_HEAD,
	PPC_INTRO,
	PPC_NOTE,
	REFERER_HOST,
	ROW_CHARGED,
	ROW_IP_UA,
	ROW_PATH,
	ROW_REFERER,
	ROW_RID,
	ROW_SAMPLE,
	ppcCharged,
	proxiesIntro
} from './shared';

export const fastapiDe: PageText = [
	{
		heading: 'Schnellstart',
		blocks: [
			null,
			'Anfragen außerhalb von `routes` gehen völlig unberührt durch.',
			{
				note: 'Bleiben Sie beim ersten Ausrollen bei `mode="monitor"` und stellen Sie Routen im Dashboard auf Durchsetzen, sobald Sie den Entscheidungen vertrauen – ohne neues Deployment. Siehe [Erste Schritte](/docs/getting-started#enforce).'
			}
		]
	},
	{
		heading: 'Modus',
		blocks: [
			{
				head: ['`mode`', 'Verhalten'],
				rows: [
					[
						'`"monitor"` (Standard)',
						'Nur protokollieren, nie eingreifen – für Entscheidungen ohne eigenen Modus.'
					],
					['`"enforce"`', 'Entscheidungen umsetzen – für Entscheidungen ohne eigenen Modus.'],
					[
						'`"off"`',
						'Notschalter: Jede Anfrage geht direkt durch. Keine API-Aufrufe, keine Events, keine Header.'
					]
				]
			},
			'Sobald die Decision-API einen Modus liefert (den der passenden Routenregel oder den Standard der Website, beides im Dashboard eingestellt), folgt ihm die Middleware; `mode` gilt nur für Entscheidungen ohne Modus, etwa fail-open-Entscheidungen. Jeder andere Wert fällt auf `"monitor"` zurück.',
			{
				note: 'Notschalter: Übergeben Sie `mode=os.environ.get("FENCEPOST_MODE", "monitor")`, setzen Sie dann `FENCEPOST_MODE=off` und starten Sie neu, um Fencepost ganz aus dem Pfad zu nehmen.'
			}
		]
	},
	{
		heading: 'Parameter',
		blocks: [
			'Schlüsselwortargumente von `FencepostMiddleware`, mit den Standardwerten aus der Signatur:',
			{
				head: ['Argument', 'Standard', 'Beschreibung'],
				rows: [
					['`key`', 'Pflicht', 'Geheimer Fencepost-Schlüssel.'],
					[
						'`mode`',
						'`"monitor"`',
						'Standard für Entscheidungen ohne eigenen Modus: `"enforce"` oder `"monitor"`. Der Modus der Decision-API hat Vorrang; `"off"` ist der Notschalter. Siehe [Modus](#mode).'
					],
					[
						'`routes`',
						'jede Route',
						'Abgedeckte Routenmuster, z. B. `"/blog/*"`. Verglichen ohne Groß-/Kleinschreibung mit dem normalisierten Pfad (`/%62log/x`, `//blog//x` und `/a/../blog/x` sind `/blog/x`).'
					],
					[
						'`on_error`',
						'`"allow"`',
						'Bei Timeout oder Fehler von Decide: `"allow"` oder `"allow-flagged"`.'
					],
					['`api_url`', '`"https://decide.fencepost.dev"`', 'Basis-URL der Decision-API.'],
					['`site`', '`None`', 'Website-Kennung.'],
					[
						'`trusted_proxies`',
						'`None`',
						'Proxys, deren `X-Forwarded-For`-Einträgen geglaubt wird. Siehe [Client-IP und Proxys](#client-ip-and-proxies).'
					]
				]
			}
		]
	},
	{
		heading: 'Client-IP und Proxys',
		blocks: [
			proxiesIntro('trusted_proxies', '`scope["client"]`'),
			null,
			{
				note: '**Geänderter Standard.** Nicht gesetzt (`None`) ist die Client-IP nur die Socket-Gegenstelle (`scope["client"]`), kein Header wird gelesen; bisher gewann der linke Eintrag von `X-Forwarded-For`, mit dem sich jeder Client seine IP aussuchen konnte. Die Middleware schreibt eine Warnung (Logger `fencepost`), wenn eine Anfrage `X-Forwarded-For` mitbringt; hinter einem Proxy setzen Sie `trusted_proxies`. Plattform-Header zählen nur aus den veröffentlichten Bereichen der Plattform, über einen vertrauten Proxy oder ohne Socket-Adresse. Uvicorns `--forwarded-allow-ips` schreibt nur `scope["client"]` um; steht es davor, übernimmt `trusted_proxies=[]` diese Gegenstelle unverändert.'
			}
		]
	},
	{
		heading: 'Was sie tut',
		blocks: [
			[
				'**Erfassen** – Client-IP (siehe [Client-IP und Proxys](#client-ip-and-proxies)), User-Agent, eine kleine, geordnete Auswahl an Headern (`accept*`, `referer`, `sec-fetch-*`, die Web-Bot-Auth-Header `signature*` und die Pay-per-Crawl-Header `crawler-max-price` / `crawler-exact-price`), Pfad und Methode. Keine Bodys, keine Cookies, keine Auth-Header.',
				'**Fast Path** – Prüfung von UA und IP gegen gecachte Crawler-Tabellen, die nach Version von der API geholt werden. Der CIDR-Abgleich nutzt `ipaddress` aus der Standardbibliothek, für IPv4 und IPv6. UAs von Rohwerkzeugen (`curl`, `python-requests`, `Scrapy`, …) werden lokal als nicht verifizierte Automatisierung eingestuft.',
				'**Entscheiden** – `POST /v1/decide` mit einem **harten Budget von 25 ms**. Entscheidungen werden je ip, ua, Methode und normalisiertem Pfad für die vom Server gelieferte TTL gecacht (begrenzt, höchstens 10.000 Einträge); eine TTL von 0 und jede Pay-per-Crawl-Entscheidung werden nie gecacht. Bei Fehler oder Timeout geht die Anfrage gemäß `on_error` weiter.',
				'**Durchsetzen** – siehe die Tabelle unten. Antworten, die das SDK erzeugt oder ergänzt, tragen `X-Fencepost-Request-Id`. Ist der wirksame Modus Überwachen (siehe [Modus](#mode)), wird nie etwas durchgesetzt.',
				'**Melden** – Stichproben-Events (jedes zehnte Zulassen, jedes Nicht-Zulassen und jedes berechnete Zulassen) gehen im Hintergrund gebündelt an `POST /v1/events`: alle 5 Sekunden oder ab 50 Events. Siehe [Events und Datenschutz](#events-and-privacy).',
				'**Lizenz erneuern** – beim Start und alle 6 Stunden wird der geheime Schlüssel gegen ein kurzlebiges JWT und eine Tabellenversion getauscht (`GET /v1/license`). Bei `402` wird das SDK wirkungslos und schreibt stündlich eine Warnung; ist die API nicht erreichbar, gilt das gecachte JWT bis zu seinem Ablauf.'
			],
			{
				head: ['Entscheidung', 'Verhalten'],
				rows: [
					[
						'`allow`',
						'unverändert durchlassen (ein berechnetes Pay-per-Crawl-Zulassen bekommt `crawler-charged`)'
					],
					['`limit`', '`429` + `Retry-After`'],
					['`cache`', 'durchlassen + Antwort-Header `X-Fencepost-Cache-Hint`'],
					['`tarpit`', 'verzögern (höchstens 5 s), dann durchlassen'],
					[
						'`block`',
						'`403` (oder der vom Server gelieferte Status) mit kurzem Text; ein Pay-per-Crawl-`402` trägt `crawler-price` und den Body von Decide'
					]
				]
			}
		]
	},
	{
		heading: 'Events und Datenschutz',
		blocks: [
			EVENTS_INTRO,
			{
				head: EVENTS_HEAD,
				rows: [
					ROW_RID,
					['`ts`', 'Sekunden seit der Epoche (Gleitkommazahl)'],
					['`site`', 'das Argument `site`, oder `null`'],
					ROW_IP_UA,
					ROW_PATH,
					[
						'`verdict`, `score`, `family`, `verified`, `mode`, `source`, `flagged`',
						'aus der Entscheidung (`family` fällt auf die Familie aus dem Fast Path zurück)'
					],
					['`raw_tool`', 'ob der Fast Path einen UA eines Rohwerkzeugs gesehen hat'],
					ROW_CHARGED,
					ROW_REFERER,
					ROW_SAMPLE
				]
			},
			[
				REFERER_HOST,
				'Von zehn Zulassungen wird eine behalten (`allow_sample_rate`, Standard 10), mit `sample_rate` gleich diesem N; jedes Nicht-Zulassen und jedes berechnete Zulassen mit `sample_rate: 1`. Anders als im Node- und Go-SDK wird ein markiertes Zulassen wie jedes andere Zulassen stichprobenartig erfasst.',
				IP_REDUCED
			]
		]
	},
	{
		heading: 'Pay-per-Crawl (Beta)',
		blocks: [
			PPC_INTRO,
			{ head: PPC_HEAD, rows: [PPC_402, ppcCharged('die Antwort der App')] },
			{ note: PPC_NOTE }
		]
	},
	{
		heading: 'Die eine Regel',
		blocks: [
			'**Das SDK wirft auf dem Pfad der Anfrage nie einen Fehler.** Timeouts, kaputte Daten, eine nicht erreichbare API, eine abgelaufene Lizenz, Fehler in der Middleware selbst – jeder Fehlerfall endet darin, dass die Anfrage an Ihre App durchgereicht wird.'
		]
	},
	{
		heading: 'Lebenszyklus',
		blocks: [
			'Hintergrundaufgaben (Lizenz erneuern, Events senden) starten bei ASGI `lifespan.startup` – oder verzögert bei der ersten passenden Anfrage, falls Ihr Server keine Lifespan-Events sendet – und werden bei `lifespan.shutdown` sauber beendet und geleert.'
		]
	}
];
