import type { PageText } from './text';

export const alertWebhooksDe: PageText = [
	{
		heading: 'Webhook einrichten',
		blocks: [
			[
				'Öffnen Sie **Alarme**, wählen Sie unter „Ziele“ **Webhook (signiertes JSON)**, fügen Sie die HTTPS-URL Ihres Endpunkts ein und fügen Sie das Ziel hinzu.',
				'Kopieren Sie den Signaturschlüssel (`whsec_…`). Er wird nur dieses eine Mal angezeigt; Fencepost speichert ihn verschlüsselt.',
				'Wählen Sie den Webhook in den Regeln, die ihn nutzen sollen. Systemalarme stellen Sie unter **Bearbeiten** ein – zusätzlich zur E-Mail an den Inhaber der Organisation oder stattdessen.',
				'Klicken Sie auf **Test senden (signierter POST)**: Ihr Endpunkt erhält ein `alert.test`-Event, und das **Zustellprotokoll** zeigt die Antwort.'
			],
			'Webhook-Ziele gehören zum selben Tarif wie die übrigen Alarmziele (ab Starter). Inhaber und Admins fügen sie hinzu, testen sie und erneuern ihre Schlüssel; jedes Mitglied kann das Zustellprotokoll lesen.'
		]
	},
	{
		heading: 'Die Anfrage',
		blocks: [
			'Je Alarm ein `POST` mit `Content-Type: application/json` und diesen Headern:',
			{
				head: ['Header', 'Wert'],
				rows: [
					['`X-Fencepost-Event`', '`alert.fired`, bei einem Test `alert.test`'],
					[
						'`X-Fencepost-Delivery`',
						'die `id` des Events; bei jeder Wiederholung gleich, so können Sie Duplikate verwerfen'
					],
					['`X-Fencepost-Timestamp`', 'Unix-Sekunden, zu denen dieser Versuch signiert wurde'],
					[
						'`X-Fencepost-Signature`',
						'`v1=<hex>`: HMAC-SHA256 von `<timestamp>.<roher Body>` mit Ihrem Schlüssel; während einer Erneuerung zwei Einträge'
					],
					['`User-Agent`', '`Fencepost-Webhooks/1`']
				]
			},
			'Antworten Sie innerhalb von 10 Sekunden mit einem beliebigen `2xx`. Der Inhalt Ihrer Antwort wird ignoriert.'
		]
	},
	{
		heading: 'Payload',
		blocks: [
			'Der Body folgt dem versionierten Schema `fencepost.alert.v1`. Innerhalb einer Version können Felder hinzukommen; ein Feld wird nie entfernt oder umgedeutet, ohne dass sich der Wert von `schema` ändert.',
			null,
			{
				head: ['Feld', 'Bedeutung'],
				rows: [
					['`schema`', 'für diese Form immer `fencepost.alert.v1`'],
					['`id`', 'Event-ID (`evt_…`), eindeutig je Alarm und Ziel'],
					['`type`', '`alert.fired` oder `alert.test`'],
					['`created_at`', 'Zeitpunkt, zu dem das Event erstellt wurde (UTC, ISO 8601)'],
					[
						'`locale`',
						'`en` oder `de`: die Sprache des Inhabers der Organisation, gilt für `title` und `summary`'
					],
					[
						'`alert.kind`',
						'`new_family`, `spike`, `block_rate`, `low_confidence`, `weekly_digest`, `anomaly`, `content_theft` oder `test`'
					],
					[
						'`alert.title`, `alert.summary`',
						'der Alarm in Worten, für eine Chat-Nachricht oder ein Ticket'
					],
					['`alert.fired_at`', 'Zeitpunkt, zu dem Regel oder Scan ausgelöst hat (UTC)'],
					['`alert.site`', '`id` und `name` der Website'],
					['`alert.dashboard_url`', 'wo Sie den Alarm in Fencepost ansehen'],
					[
						'`alert.data`',
						'die Zahlen hinter dem Alarm, je Art; `anomaly` und `content_theft` enthalten `items` (eines je Fund), `weekly_digest` die Woche'
					]
				]
			}
		]
	},
	{
		heading: 'Signatur prüfen',
		blocks: [
			'Berechnen Sie den HMAC über den Zeitstempel, einen Punkt und den rohen Body genau so, wie er ankam (vor jedem JSON-Parsen), vergleichen Sie ihn in konstanter Zeit mit jedem `v1=`-Wert und lehnen Sie Zeitstempel ab, die mehr als fünf Minuten von Ihrer Uhr abweichen.',
			null,
			null,
			{
				note: 'Ohne die Prüfung des Zeitstempels könnte eine mitgeschnittene Anfrage später erneut eingespielt werden. Speichern Sie die verarbeiteten `X-Fencepost-Delivery`-IDs, wenn Wiederholungen innerhalb der fünf Minuten für Sie eine Rolle spielen.'
			}
		]
	},
	{
		heading: 'Schlüssel erneuern',
		blocks: [
			'**Schlüssel erneuern** auf der Alarm-Seite erzeugt einen neuen Schlüssel und zeigt ihn einmal an. 24 Stunden lang wird jede Anfrage mit dem neuen und dem bisherigen Schlüssel signiert (zwei `v1=`-Einträge), so können Sie Ihren Endpunkt umstellen, ohne einen Alarm zu verlieren.'
		]
	},
	{
		heading: 'Wiederholungen und Zustellprotokoll',
		blocks: [
			[
				'Netzwerkfehler, Zeitüberschreitungen und die Antworten `408`, `429` und `5xx` werden wiederholt: nach etwa 2 s, 10 s, 1 min, 5 min, 30 min, 2 h und 6 h (jeweils ±20 %), höchstens 8 Versuche innerhalb von 24 Stunden. Jede andere Antwort ist endgültig. Jeder Versuch trägt dieselbe `X-Fencepost-Delivery`-ID.',
				'Einer Weiterleitung (`3xx`) wird nie gefolgt; sie zählt als fehlgeschlagene Zustellung. Tragen Sie die endgültige URL als Ziel ein.',
				'Tests werden einmal versucht.',
				'Das **Zustellprotokoll** behält je Webhook die letzten 50 Versuche: Zeit, Event, Versuch, HTTP-Status oder Fehler, Status (ausstehend, wird wiederholt mit dem nächsten Versuch, wiederholt, zugestellt, fehlgeschlagen) und Dauer.',
				'Webhook-Zustellungen werden im selben Schritt in der Datenbank eingereiht, in dem der Alarm gespeichert wird; ein Neustart oder Absturz verliert sie also nicht: Die nächste Control Plane übernimmt sie. Bei mehreren Control Planes übernimmt jeweils eine davon eine Zustellung. Die Zustellung erfolgt mindestens einmal – verwerfen Sie Duplikate anhand der Zustell-ID.'
			]
		]
	},
	{
		heading: 'Welche Adressen erlaubt sind',
		blocks: [
			'Fencepost sendet Webhooks nur ins öffentliche Internet, damit sich über ein Ziel nicht das Netz erreichen lässt, in dem Fencepost läuft.',
			[
				'Nur `https://`, ohne Benutzernamen oder Passwort in der URL.',
				'Keine privaten, Loopback-, Link-Local-, Carrier-Grade-NAT-, Multicast- oder reservierten Adressen – IPv4 und IPv6, auch IPv4-Adressen in IPv6-Schreibweise (`::ffff:10.0.0.1`, 6to4, NAT64). Namen wie `localhost`, `*.local` oder `*.internal` werden ebenfalls abgelehnt.',
				'Der Host wird beim Speichern des Ziels und bei jeder Verbindung erneut aufgelöst; ist auch nur eine seiner Adressen nicht öffentlich, wird nichts gesendet. Fencepost verbindet sich mit genau der geprüften Adresse, eine zwischendurch geänderte DNS-Antwort kann die Anfrage also nicht umlenken.',
				'Proxy-Einstellungen aus der Umgebung werden ignoriert; der Verbindungsaufbau bricht nach 5 Sekunden ab, die ganze Anfrage nach 10.'
			]
		]
	},
	{
		heading: 'Sprachen und andere Ziele',
		blocks: [
			'Slack-Nachrichten und die Texte der Webhooks sind in der Sprache des Inhabers der Organisation verfasst (Deutsch oder Englisch), wie die E-Mails. E-Mails an den Inhaber folgen dessen Benachrichtigungseinstellungen (Einstellungen → Benachrichtigungen); Slack und Webhooks gehören der Organisation und haben keinen persönlichen Schalter.'
		]
	}
];
