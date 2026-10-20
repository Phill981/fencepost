import type { PageText } from './text';

export const detectionDe: PageText = [
	{
		heading: 'Der Score',
		blocks: [
			'Jeder Aufruf von `POST /v1/decide` wird im Arbeitsspeicher bewertet – keine Datenbank auf dem Pfad der Anfrage. Der Score ist die begrenzte Summe der Gewichte der Belege, die angeschlagen haben: `score = clamp(0, 100, Σ weight·evidence)`. Die Gewichte sind von Hand gesetzte Startwerte („erst Regeln, später ein Modell“).',
			'Die Antwort enthält das `verdict`, den `score`, die `family` (`operator:botname`, `spoofed:<claimed>` oder `unknown`), ob sie `verified` ist, eine Cache-Dauer `ttl` für die Entscheidung, den `reason` (die Richtlinienregel, die gegriffen hat), den HTTP-`status`, den das SDK zurückgeben soll, und den wirksamen `mode`.'
		]
	},
	{
		heading: 'Reihenfolge nach Aufwand',
		blocks: [
			'Die Schichten sind nach Aufwand geordnet: Günstige laufen bei jeder Anfrage, teure nur, wenn die günstigen kein klares Bild geben. Konkret greifen Verhalten, JA4, der HTTP/2-Fingerprint und die Reputation nur, wenn es keine erklärte Identität gibt und der Score nach den Schichten 1–3 noch unter 60 liegt. Die gemeinsame Reputation läuft zuletzt und nur, solange der Score noch im unsicheren Bereich liegt.',
			'Noch davor kann der Fast Path des SDK lokal antworten – ein UA-Token mit einer IP in den veröffentlichten Bereichen der Familie oder ein UA eines Rohwerkzeugs –, ganz ohne API-Aufruf.'
		]
	},
	{
		heading: '1. Erklärte Identität',
		blocks: [
			'Der User-Agent wird mit den Tabellen der Bot-Familien (`packages/bots/bots.json`) abgeglichen; das längste Token gewinnt.',
			[
				'Familie mit veröffentlichten IP-Bereichen und IP **innerhalb** davon → verifiziert (Score 90).',
				'IP **außerhalb** der veröffentlichten Bereiche → **Imitator**: Score ≥ 95, Familie `spoofed:<claimed>`.',
				'Keine veröffentlichten Bereiche → die Angabe wird so übernommen (75, nicht verifiziert). Das gilt auch für Suchmaschinen, deren Bereiche in den Tabellen leer sind: Nicht prüfbar ist nicht dasselbe wie gefälscht.',
				'Verifizierte Suchmaschinen gehören zur Richtliniengruppe `search_engine`, die standardmäßig zulässt.'
			]
		]
	},
	{
		heading: 'Web Bot Auth',
		blocks: [
			'Schicht 1 prüft auch **Web Bot Auth** – HTTP Message Signatures (RFC 9421) mit Ed25519-Schlüsseln, die der Betreiber in einem Schlüsselverzeichnis veröffentlicht. Eine gültige Signatur belegt den Betreiber unabhängig von der Quell-IP: Sie setzt `verified: true` für die Familie, für die der Origin bürgt (Score 90), und **hat Vorrang vor der Prüfung der IP-Bereiche**. OpenAI signiert seinen Agent-Traffic auf diese Weise.',
			[
				'Schlüssel werden im Hintergrund von `https://<Signature-Agent origin>/.well-known/http-message-signatures-directory` geholt, nie auf dem heißen Pfad, und 1 h gecacht.',
				'Abgerufen werden nur zugelassene Origins: Familien, deren Tabelleneintrag `wba` unter `verify` führt, plus `WBA_EXTRA_ORIGINS`.',
				'`@authority` und `signature-agent` müssen abgedeckt sein; `created` ist Pflicht; `alg` muss, wenn vorhanden, `ed25519` sein.',
				'Eine ungültige Signatur, ein nicht erreichbares Verzeichnis oder ein nicht zugelassener Origin gelten als gar keine Signatur – nie für sich allein als Imitation.'
			],
			{
				note: 'Für WBA muss das SDK die Header `signature`, `signature-input` und `signature-agent` sowie die `authority` (Host), die der Server gesehen hat, weitergeben. Ohne `authority` lässt sich keine Signatur prüfen; die Anfrage wird dann einfach ohne WBA bewertet.'
			}
		]
	},
	{
		heading: '2. Netzwerk',
		blocks: [
			{
				head: ['Signal', 'Gewicht'],
				rows: [
					[
						'Quell-IP in einem Rechenzentrumsbereich (Startliste mit CIDRs von AWS/GCP/Azure/Hetzner/DO)',
						'+25'
					],
					[
						'UA eines Rohwerkzeugs (`python-requests`, `curl`, `Go-http-client`, `Scrapy`, …)',
						'+50'
					],
					['Kein `Accept-Language`-Header', '+10'],
					['Kein `Accept`-Header', '+8'],
					['Kein `Referer`-Header', '+5']
				]
			},
			'Die Rechenzentrumsliste ist bewusst eine kleine Startliste, keine vollständige ASN-Tabelle.'
		]
	},
	{
		heading: '3. Verhalten',
		blocks: [
			'Der Zustand wird je Quelle (`site:ip`) gehalten, in Redis, wenn `REDIS_URL` gesetzt ist, sonst im Arbeitsspeicher. Jeder Pfad ist fail-open: Ein Speicherfehler bedeutet „kein Signal“.',
			{
				head: ['Signal', 'Gewicht'],
				rows: [
					['Rate je IP ≥ 30 Anfragen/min', '+10'],
					['Rate je IP ≥ 120 Anfragen/min', '+20'],
					[
						'Treffer auf einem **Honeypot**-Pfad (z. B. `/wp-login.php`, `/.env`, `/.git/*`, `/xmlrpc.php`)',
						'+40'
					],
					['Quell-IP hat in der letzten Stunde einen Honeypot getroffen', '+20'],
					[
						'**Asset-Verhältnis**: ≥ 10 Anfragen mit fast keinen Asset-Abrufen (Browser laden JS/CSS/Bilder, Scraper nicht)',
						'+15'
					],
					[
						'**Timing**: gleichmäßige Abstände zwischen Anfragen (Variationskoeffizient < 0,15, mittlerer Abstand < 10 s, ≥ 8 Abstände)',
						'+15'
					]
				]
			}
		]
	},
	{
		heading: '4. JA4-TLS-Fingerprint',
		blocks: [
			'Gibt das SDK einen `ja4`-Fingerprint weiter, zählt die Decision-API die verschiedenen User-Agents und die Anfragerate je Fingerprint. Ein einzelner TLS-Stack, der durch viele UAs rotiert, ist ein klassisches Ausweichmuster; ein Browser-UA auf einer TLS-Form von Go oder Python ist ein Widerspruch. Ein fehlendes `ja4` ist immer neutral.',
			{
				head: ['Signal', 'Gewicht'],
				rows: [
					['Ein JA4 mit mehr als 5 verschiedenen UA-Strings in 10 Minuten', '+25'],
					['JA4 entspricht einer bekannten TLS-Form eines Rohwerkzeugs (Startliste)', '+20']
				]
			}
		]
	},
	{
		heading: 'HTTP/2-Fingerprint',
		blocks: [
			'Sendet das SDK einen `h2`-Wert, bewertet die Decision-API den HTTP/2-Fingerprint des Clients im Akamai-Format (E. Shuster, „Passive Fingerprinting of HTTP/2 Clients“, Black Hat EU 2017): die Parameter des SETTINGS-Frames, das erste WINDOW_UPDATE der Verbindung, PRIORITY-Frames und die Reihenfolge der Pseudo-Header, zum Beispiel `1:65536;2:0;4:6291456;6:262144|15663105|0|m,a,s,p` (Chrome). Echte Browser und HTTP-Bibliotheken senden unterschiedliche Werte, auch wenn der User-Agent lügt.',
			{
				head: ['Signal', 'Gewicht'],
				rows: [
					[
						'Browser-UA auf einem bekannten Fingerprint einer Bibliothek (Go, curl, httpx, node)',
						'+35'
					],
					['Dasselbe bei einer Teilerfassung (natives `node:http2`)', '+25'],
					['Browser-UA auf dem Fingerprint eines anderen Browsers', '+20'],
					['Ein Fingerprint mit mehr als 5 verschiedenen UAs von einer IP in 10 Minuten', '+15'],
					['Fingerprint passt zu dem Browser, den der UA angibt', '−5']
				]
			},
			'Das ist ein Beleg, nie allein ein Grund zum Blockieren: Die positiven Gewichte ergeben zusammen höchstens +50, unter der Grenze von 60 zum Bereich „wahrscheinlich automatisiert“. Ein fehlender, kaputter oder unbekannter Fingerprint ist neutral. Die bekannten Fingerprints sind eine kleine, belegte **Startliste** (Browser-Aufnahmen aus den Test-Signaturen von curl-impersonate, lokal gemessene Werte von Bibliotheken), keine Datenbank. Werkzeuge, die den Fingerprint eines Browsers kopieren, etwa curl-impersonate, fängt der Abgleich mit der Startliste nicht; der Rotationszähler und die anderen Schichten greifen trotzdem.',
			{
				head: ['woher der Fingerprint kommt', 'was verfügbar ist'],
				rows: [
					[
						'Ein vorgeschalteter Proxy, der ihn berechnet und einen Header setzt (SDKs geben standardmäßig `x-h2-fingerprint` weiter; der Name ist einstellbar)',
						'Vollständiger Fingerprint. nginx mit dem Modul nginx-ssl-fingerprint stellt `$http2_fingerprint` bereit. Der Proxy muss den Header überschreiben, sonst können Clients ihn selbst setzen.'
					],
					[
						'Node-SDK auf einem `node:http2`-Server',
						'Teilweise: SETTINGS (wirksame Werte, also ohne Reihenfolge und ohne Standardwerte) und die Reihenfolge der Pseudo-Header; WINDOW_UPDATE und PRIORITY sind nicht sichtbar und werden als `*` gesendet. Nur verwendet, wenn die Anfrage keine Proxy-Header trägt.'
					],
					[
						'Go `net/http` und andere App-Server',
						'Nicht verfügbar: Handler sehen die HTTP/2-Frames nie.'
					]
				]
			}
		]
	},
	{
		heading: '5. Client-Challenge',
		blocks: [
			'Je Website einschaltbar. Ist sie aktiv und landet eine Anfrage auf einer passenden Route im unsicheren Bereich (20–60), bittet die Antwort das SDK, bei HTML-Navigationen eine kleine Proof-of-Work-Seite auszuliefern. Ein gelöstes Token (im Cookie `_fencepost` gespeichert, an das Quell-/24 bzw. -/48 gebunden, 30 Minuten gültig) **zieht 30** vom Score späterer Anfragen ab. Ein ungültiges oder abgelaufenes Token zählt als kein Token, nie als Blockade.',
			'Sie erhöht die Kosten des Scrapings. Sie ist kein CAPTCHA und behauptet nicht, einen entschlossenen Angreifer aufzuhalten. Einrichtung: [Richtlinien → Client-Challenge](/docs/policies#client-challenge).'
		]
	},
	{
		heading: '6. Gemeinsame Reputation',
		blocks: [
			'Ein eigener Scorer-Dienst liest den Event-Strom und schreibt eine zusammengefasste Reputation je Netzpräfix (/24 bzw. /48) und je JA4-Fingerprint. Die Werte klingen mit einer Halbwertszeit von etwa 2 h ab und verfallen nach 6 h. Die Decision-API liest sie nur, cacht Abfragen 60 s und überspringt die Schicht still, wenn Redis oder ein Schlüssel fehlt.',
			{
				head: ['Signal', 'Gewicht'],
				rows: [
					['Reputation ≥ 70', '+20'],
					['Reputation 40–69', '+10']
				]
			},
			'Die Reputation nutzt nur zusammengefasste Scores je Netzkennung – nie Rohlogs –, daher kann kein Kunde den Traffic eines anderen sehen.'
		]
	},
	{
		heading: 'Score-Bereiche',
		blocks: [
			{
				head: ['Score', 'Bereich'],
				rows: [
					['0–20', 'Mensch'],
					['20–60', 'unsicher'],
					['60–85', 'wahrscheinlich automatisiert'],
					['85–100', 'bestätigt']
				]
			},
			'Unter 60 und ohne erklärte Identität bleibt die Familie `unknown`. Score und Familie führen zu einer Richtliniengruppe – siehe [Richtlinien](/docs/policies#groups).'
		]
	},
	{
		heading: 'Fail-open-Garantien',
		blocks: [
			[
				'Panics und interne Fehler bei `/v1/decide` liefern `{"verdict":"allow","reason":"error:..."}` mit HTTP 200.',
				'Die SDKs setzen beim Decide-Aufruf einen harten Timeout von 25 ms und wenden bei Ablauf `onError` an (zulassen oder markiert zulassen).',
				'Richtlinien je Website werden 60 s gecacht und im Hintergrund erneuert; der heiße Pfad wartet nie, und solange dient ein eingebauter Standard.',
				'Eine kaputte Datei mit Bot-Tabellen ersetzt beim Neuladen nie einen funktionierenden Stand.',
				'Ist die API nicht erreichbar, arbeitet das SDK mit seiner gecachten Lizenz und den Tabellen weiter, bis das JWT abläuft (24 h), und wird dann zu einem wirkungslosen Durchreicher.'
			]
		]
	}
];
