import type { PageText } from './text';

export const privacyDe: PageText = [
	{
		heading: 'Nur Metadaten',
		blocks: [
			'Es gibt keinen CDN- oder DNS-Proxy: Ihr Traffic läuft nie über Fencepost. Je Anfrage sendet das SDK einen kompakten Satz an Merkmalen an die Decision-API – Client-IP, User-Agent, eine kleine, geordnete Auswahl an Headern (`accept*`, `referer`, `sec-fetch-*`), Pfad, Methode und, falls vorhanden, das Challenge-Token.',
			'Keine Bodys von Anfrage oder Antwort, keine Cookies außer dem Fencepost-Token, keine Auth-Header. Ist eine Anfrage mit Web Bot Auth signiert, werden die Signatur-Header, der `Host` und der Query-String weitergegeben, damit sich die Signatur prüfen lässt; unsignierte Anfragen senden nur den Pfad.',
			'Getrennt davon meldet das SDK einen stichprobenartigen Strom von **Events** für das Dashboard. Der Rest dieser Seite beschreibt, was diese Events enthalten und was mit ihnen geschieht.'
		]
	},
	{
		heading: 'Was eine Event-Zeile enthält',
		blocks: [
			'Die SDKs senden ihre eigenen kompakten Zeilen (je SDK unter „Events und Datenschutz“ in der Doku zu [Node](/docs/nextjs#events-and-privacy), [Python](/docs/fastapi#events-and-privacy) und [Go](/docs/go#events-and-privacy) aufgeführt). Die Decision-API bildet jede auf die Analysetabelle ab, bevor sie gespeichert wird. Eine gespeicherte Zeile hat genau diese Spalten:',
			{
				head: ['Spalte', 'Inhalt'],
				rows: [
					['`ts`', 'Zeitpunkt der Anfrage (auf die Millisekunde)'],
					['`site_id`', 'die Website der Lizenz, die das Event gesendet hat'],
					['`request_id`', 'die Request-ID des SDK'],
					['`route`', 'Pfad der Anfrage ohne Query-String oder Fragment'],
					['`method`, `status`', 'HTTP-Methode; Status (die SDKs melden ihn nicht, daher 0)'],
					['`family`, `verified`, `score`, `verdict`, `mode`', 'die Entscheidung'],
					['`ip_prefix`', 'das /24- (IPv4) bzw. /48-Netz (IPv6) des Clients, nie die Adresse'],
					[
						'`ua_hash`',
						'die ersten 8 Bytes eines schlüsselbasierten HMAC-SHA-256 des User-Agents (ein Pseudonym: ohne den Schlüssel des Betreibers nicht umkehrbar)'
					],
					['`asn`, `country`, `ja4`, `latency_us`', 'bei SDK-Events leer (kein SDK meldet sie)'],
					['`fastpath`', '1, wenn das SDK lokal entschieden hat'],
					['`referer_host`', 'Host eines Referers von einer anderen Website, oder leer'],
					['`sample_rate`', 'für wie viele Anfragen die Zeile steht']
				]
			},
			'Felder, die die SDKs senden, die aber nicht gespeichert werden: die rohen Werte `ip` und `ua`, `flagged`, `raw_tool` (Python) und `source` über das Fast-Path-Bit hinaus. Von den SDKs meldet nur Python `verified`; Zeilen von Node und Go werden mit `verified = 0` gespeichert.'
		]
	},
	{
		heading: 'Rohe IPs und User-Agents',
		blocks: [
			'Die rohe Client-IP und der User-Agent erreichen den Analysespeicher nie. Die Decision-API kürzt sie bei der Annahme (`POST /v1/events`), bevor die Zeile in die Warteschlange kommt: Aus der IP wird ihr /24- bzw. /48-Netzpräfix, aus dem User-Agent ein 64-Bit-Hash. Die aus dem User-Agent ermittelte Familie wird neben dem Hash gespeichert.',
			'Der Entscheidungsaufruf selbst (`POST /v1/decide`) bekommt die volle IP und den User-Agent, weil die Entscheidung von ihnen abhängt. Das SDK cacht Entscheidungen je IP, User-Agent, Methode und Pfad für die TTL der Entscheidung im Arbeitsspeicher.'
		]
	},
	{
		heading: 'Referer: nur der Host',
		blocks: [
			'Um Besuche zu zählen, die von KI-Assistenten kommen, tragen Events `referer_host`: nur den Host des `Referer`-Headers und nur bei Verweisen von anderen Websites.',
			[
				'Kleingeschrieben, ohne Schema, Port, Pfad, Query, Fragment, Zugangsdaten, abschließenden Punkt oder führendes `www.`. Nur Referer mit `http` und `https` zählen.',
				'Leer, wenn der Referer fehlt, sich nicht auswerten lässt oder auf den Host der Anfrage selbst zeigt (`x-forwarded-host`, sonst `host`): Navigation innerhalb der Website ist kein Verweis.',
				'Die Decision-API kürzt den Wert noch einmal auf den reinen Host, auch wenn ein Sender eine volle URL schickt.',
				'Das Node-, Python- und Go-SDK und die Cloudflare-Worker-Vorlage senden ihn alle.'
			]
		]
	},
	{
		heading: 'Bindung an die Website',
		blocks: [
			'Jedes Event wird unter der Website der Lizenz gespeichert, die es gesendet hat. Die Decision-API überschreibt die `site`, die die Zeile angibt, damit der Schlüssel einer Website keine Events in die Auswertung einer anderen schreiben kann.'
		]
	},
	{
		heading: 'Stichproben und gewichtete Zählungen',
		blocks: [
			'Die SDKs behalten eines von zehn einfachen Zulassungen und jedes Nicht-Zulassen. Node und Go behalten außerdem jedes markierte Zulassen (`onError: "allow-flagged"`); Python erfasst diese wie jedes andere Zulassen stichprobenartig.',
			'Jede behaltene Zeile trägt `sample_rate`: 10 bei einem Stichproben-Zulassen, 1 bei allem anderen. Die Decision-API begrenzt den Wert auf 1..1000. Anfragezahlen summieren `sample_rate`, statt Zeilen zu zählen, ein Stichproben-Zulassen zählt also als die zehn Anfragen, für die es steht.',
			{
				note: 'Jedes SDK und die Cloudflare-Worker-Vorlage senden `sample_rate`. Zeilen, die gespeichert wurden, bevor es die Spalte `sample_rate` gab, zählen 1, daher bleibt zugelassener Traffic aus dieser Zeit etwa um den Faktor 10 untererfasst.'
			}
		]
	},
	{
		heading: 'Aufbewahrung',
		blocks: [
			[
				'Rohe Request-Events verfallen nach 30 Tagen (eine ClickHouse-TTL auf der Events-Tabelle).',
				'Eine stündliche Zusammenfassung (Zeilenzahlen je Website, Familie und Entscheidung) wird 13 Monate aufbewahrt.',
				'Einträge der gemeinsamen Reputation verfallen nach 6 Stunden (siehe unten).'
			]
		]
	},
	{
		heading: 'Öffentlicher Bot-Bericht',
		blocks: [
			'Ein Inhaber oder Admin einer Website kann einen teilbaren Bericht über den Bot-Traffic der Website veröffentlichen (Einstellungen → Öffentlicher Bericht). Er ist **aus**, bis jemand einen Freigabelink anlegt, und jeder mit dem Link kann den Bericht ohne Anmeldung lesen.',
			[
				'**Veröffentlicht:** die erste Domain der Website (oder „A Fencepost site“, wenn der Name verborgen ist), der Zeitraum (7 oder 30 Tage), die Gesamtzahl der Anfragen auf 2 signifikante Stellen gerundet und Anteile: automatisiert, je Traffic-Klasse, die 10 größten automatisierten Familien (nur öffentlicher Katalogname, Betreiber und Zweck), blockiert und Crawler-Imitatoren.',
				'Anteile zeigen ab 1 % eine Nachkommastelle; alles darunter erscheint als „<1 %“, nie als kleine genaue Zahl.',
				'**Nie veröffentlicht:** Routen oder Pfade, IPs oder Präfixe, ASNs, Länder, TLS-Fingerprints, User-Agents, genaue Zahlen, Inhalt oder Aktionen der Richtlinie, IDs von Website oder Organisation, das Link-Token.',
				'**Widerrufbar:** Wird die Freigabe gelöscht, antwortet der Link sofort mit 404 (der Widerruf wird bei jeder Anfrage geprüft). Ein neuer Link widerruft den alten. Nachgelagerte HTTP-Caches können bis zu 5 Minuten eine Kopie halten.',
				'Das Token wird einmal angezeigt; gespeichert wird nur sein SHA-256.'
			]
		]
	},
	{
		heading: 'Cookies',
		blocks: [
			'Fencepost setzt bei Ihren Besuchern keine Cookies, es sei denn, Sie schalten die [Client-Challenge](/docs/policies#client-challenge) ein. Dann hält ein einzelnes Token `_fencepost` den gelösten Proof-of-Work: gebunden an das Netzpräfix des Besuchers und 30 Minuten gültig.'
		]
	},
	{
		heading: 'Gemeinsame Reputation',
		blocks: [
			'Die gemeinsame Reputation nutzt nur zusammengefasste Scores je Netzkennung: IP-Präfix (/24 bzw. /48), ASN und TLS-Fingerprint. Die Zähler werden mit `sample_rate` gewichtet, klingen mit einer Halbwertszeit von etwa 2 h ab und verfallen nach 6 h. Kein Kunde kann den Traffic eines anderen sehen.'
		]
	},
	{
		heading: 'Wo die Daten liegen',
		blocks: [
			'Jede Website hat eine Datenregion: `eu` (der Standard) oder `us` (auf Wunsch, gewählt beim Anlegen der Website oder unter Einstellungen → Daten). Die Region bestimmt, welcher Analysespeicher die Events der Website hält, und die Software setzt das bei jedem Schreiben und Lesen durch:',
			[
				'Die Lizenz, die das SDK holt, nennt die Region der Website, und die Decision-API schreibt jedes Event-Bündel (und jede Zeile des Pay-per-Crawl-Ledgers) nur in den Speicher dieser Region: ihr ClickHouse und, mit der Kafka-Pipeline, ihr eigenes Topic und ihren eigenen Scorer.',
				'Hat eine Region keinen Speicher, werden ihre Events verworfen und gezählt. Sie werden nie stattdessen in eine andere Region geschrieben.',
				'Dashboard, Berichte, Alarme und Wochenberichte lesen jede Website nur aus dem Speicher ihrer eigenen Region. Ansichten über mehrere Websites (Portfolio, Kundenberichte) fragen jede Region nach ihren eigenen Websites und fassen die Summen zusammen.',
				'Die gemeinsame Reputation wird je Region gehalten: Der Scorer einer Region schreibt sie in den Speicher dieser Region, und Entscheidungen für eine Website sehen nur die Reputation ihrer eigenen Region.'
			],
			'Die Region einer Website steht fest, sobald ihr Schlüssel benutzt oder etwas gespeichert wurde, weil ein Wechsel ihre Historie auf zwei Speicher aufteilen würde. Eine bestehende Website in eine andere Region zu verschieben, wird nicht unterstützt: Legen Sie stattdessen eine neue Website in der anderen Region an.',
			{
				note: '**Was die Datenresidenz noch nicht abdeckt.** Sie gilt für gespeicherte Auswertungsdaten. Sie gilt nicht für den Pfad der Anfrage: Entschieden wird von der Decision-API, die das SDK aufruft, und deren kurzlebige Zähler (Ratenbegrenzung, Verhalten, Messung – Minuten bis Stunden) liegen dort. Eine Decision-API je Region zu betreiben, ist eine Frage des Deployments, nicht etwas, das die Software erzwingt. Benchmarks können Websites über Regionen hinweg vergleichen, nur mit Prozentwerten je Website. Die Control Plane ist ein einzelnes Deployment, das beim Öffnen einer Ansicht den Speicher jeder Region liest und das Gelesene nur in kurzlebigen Caches im Arbeitsspeicher hält. Das optionale Merkmals-Log für das Modelltraining schreibt nur in den `eu`-Speicher. Das Repository bringt ein lokales Labor mit einem `eu`- und einem `us`-Speicher mit, kein Produktions-Hosting; wo jede Region physisch läuft, hängt also vom Deployment ab.'
			}
		]
	},
	{
		heading: 'Rollen',
		blocks: [
			'IP-Adressen und Fingerprints sind personenbezogene Daten im Sinne der DSGVO. Fencepost verarbeitet sie im Auftrag seiner Kunden, auf Grundlage eines Auftragsverarbeitungsvertrags: siehe [Vertrauen & Sicherheit](/docs/trust#dpa). Die Erkennung ist nach bestem Bemühen; Fencepost ist keine Sicherheitsgarantie.'
		]
	}
];
