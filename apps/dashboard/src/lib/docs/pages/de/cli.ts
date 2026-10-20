import type { PageText } from './text';

export const cliDe: PageText = [
	{
		heading: 'Installation',
		blocks: [
			null,
			[
				'Funktioniert offline. Kein Konto, kein API-Schlüssel, keine Netzwerkaufrufe, keine Telemetrie.',
				'Keine Abhängigkeiten außer der Standardbibliothek von Python 3.12+.',
				'Bringt die Fencepost-Crawler-Tabelle mit den veröffentlichten IP-Bereichen der Betreiber mit.'
			]
		]
	},
	{
		heading: 'Verwendung',
		blocks: [
			null,
			'Liest kombinierte Logs von nginx/Apache, JSON-Zeilen (Log-Drains von Vercel, Cloudflare Logpush, GCP, die meisten CDNs) und Caddy-JSON. `.gz`-Dateien und stdin funktionieren auch.'
		]
	},
	{
		heading: 'Optionen',
		blocks: [
			{
				head: ['Option', 'Bedeutung'],
				rows: [
					[
						'`--format auto|combined|json|caddy`',
						'Log-Format; `auto` (Standard) erkennt es an den ersten Zeilen jeder Datei'
					],
					['`--json`', 'derselbe Bericht als JSON (Schema `fencepost-cli/report@1`)'],
					[
						'`--top N`',
						'Zeilen je Abschnitt (Text standardmäßig 10; JSON listet alles, sofern nicht gesetzt)'
					],
					[
						'`--color auto|always|never`',
						'ANSI-Farben; `auto` nur im Terminal und beachtet `NO_COLOR`'
					],
					['`--quiet-footer`', 'lässt den einzeiligen Hinweis auf Fencepost am Ende weg']
				]
			},
			'Kaputte Zeilen werden gezählt und übersprungen, nie ein Abbruch. Der Exit-Code ist 0, wenn mindestens eine Anfrage gelesen wurde, 1, wenn keine auswertbar war, und 2 bei einem Fehler in der Verwendung oder mit einer Datei.'
		]
	},
	{
		heading: 'So funktioniert die Klassifizierung',
		blocks: [
			[
				'Der User-Agent wird ohne Groß-/Kleinschreibung mit jedem UA-Token der Tabelle abgeglichen; das längste passende Token gewinnt (`Applebot-Extended` schlägt `Applebot`).',
				'Veröffentlicht die gefundene Familie oder Suchmaschine IP-Bereiche, wird die IP der Anfrage dagegen geprüft: innerhalb ist **verifiziert**, außerhalb ein **Imitator**.',
				'Veröffentlicht der Betreiber keine Bereiche, ist die Anfrage offline **nicht prüfbar**. Der gehostete Dienst prüft zusätzlich Web-Bot-Auth-Signaturen; die CLI tut das bewusst nicht, damit sie nie das Netz berührt.',
				'Rohe HTTP-Werkzeuge (curl, python-requests, Go-http-client, Scrapy, …) sind **nicht verifizierte Automatisierung**. Alles andere ist **Mensch oder unbekannt**.'
			],
			'Die Zeile mit den Bytes erscheint nur, wenn das Log eine Antwortgröße enthält. Keine Kostenschätzungen: Bytes sind, was das Log sagt, nicht mehr.'
		]
	}
];
