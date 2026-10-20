import type { PageText } from './text';

export const managementApiDe: PageText = [
	{
		heading: 'Authentifizierung',
		blocks: [
			'Anfragen an `/api/v1/*` authentifizieren sich mit einem Sitzungs-Cookie des Dashboards **oder** `Authorization: Bearer <mgmt token>` und gelten für die Organisation des Tokens. Management-Tokens handeln innerhalb ihrer Organisation mit Admin-Rechten.',
			'Legen Sie ein Token im Dashboard an (Einstellungen → API-Tokens) oder mit `POST /api/v1/orgs/{org_id}/tokens`. Das Geheimnis wird nur einmal angezeigt.',
			null,
			'Eine interaktive OpenAPI-Doku liefert die Control Plane unter `/docs`.'
		]
	},
	{
		heading: 'Organisationen und Websites',
		blocks: [
			{
				head: ['Endpunkt', 'Zweck'],
				rows: [
					[
						'`/api/v1/orgs`',
						'Organisationen anlegen, lesen, ändern, löschen; Mitglieder (Einladung per E-Mail); Management-Tokens; Audit-Log (`/orgs/{id}/audit`)'
					],
					[
						'`/api/v1/orgs/{id}/sites`, `/api/v1/sites/{id}`',
						'Websites anlegen, lesen, ändern, löschen (Website-Grenzen des Tarifs werden durchgesetzt; `default_mode: enforce` braucht Starter oder höher)'
					],
					[
						'`/api/v1/sites/{id}/keys`',
						'anlegen (`fp_live_…`/`fp_test_…`, Geheimnis **einmal** angezeigt, gespeichert als sha256), erneuern (der alte Schlüssel bleibt 24 h gültig), maskierte Liste'
					],
					['`/api/v1/bot-families`', 'Katalog der Bot-Familien, nur lesend'],
					[
						'`/api/v1/sites/{id}/report-share`',
						'der freiwillige [öffentliche Bot-Bericht](/docs/privacy#public-report): `GET` die aktive Freigabe, `POST` `{range, showName}` legt eine an (Token **einmal** angezeigt, widerruft jede frühere), `PATCH` ändert ihre Einstellungen, `DELETE` widerruft sie. Der Bericht selbst ist `GET /public/report/{token}`, ohne Anmeldung.'
					]
				]
			}
		]
	},
	{
		heading: 'Richtlinien und Zulassungslisten',
		blocks: [
			{
				head: ['Endpunkt', 'Zweck'],
				rows: [
					['`GET /api/v1/sites/{id}/policy`', 'aktuelle Richtlinie'],
					['`PUT /api/v1/sites/{id}/policy/draft`', 'einen Entwurf speichern'],
					[
						'`POST /api/v1/sites/{id}/policy/compile`',
						'prüfen, die Version erhöhen, Routenregeln und einen Audit-Log-Eintrag schreiben. Das kompilierte JSON ist genau das, was die Decision-API verarbeitet.'
					],
					[
						'`/api/v1/sites/{id}/robots.txt`',
						'`Disallow`-Zeilen für die Familien, die die aktive Richtlinie blockiert'
					],
					['`/api/v1/sites/{id}/allowlist`', 'Zulassungsliste anlegen, lesen, ändern, löschen'],
					[
						'`GET /api/v1/blocked?range=`',
						'Familien, die die Richtlinie blockiert oder drosselt, und warum (Ausnahme für die Familie, Routenregel oder Standard der Website), plus die Zulassungsliste'
					],
					[
						'`POST /api/v1/blocked/action`',
						'`{family, action: allow|block|limit|clear}` setzt oder entfernt eine Ausnahme für eine Familie (neue Version + Audit-Log)'
					]
				]
			},
			null,
			'Die Decision-API übernimmt eine neue Richtlinienversion bei ihrer nächsten Aktualisierung nach 60 s. Den Vorrang beschreibt [Richtlinien](/docs/policies#precedence).'
		]
	},
	{
		heading: 'Nutzung, Events und Alarme',
		blocks: [
			{
				head: ['Endpunkt', 'Zweck'],
				rows: [
					['`/api/v1/sites/{id}/usage`', 'stündliche Entscheidungszähler'],
					[
						'`/api/v1/sites/{id}/events`',
						'Request-Events (feste Demodaten mit `"demo": true`, wenn ClickHouse nicht eingerichtet ist)'
					],
					[
						'`/api/v1/sites/{id}/alert-rules`, `…/alert-events`',
						'Alarmregeln anlegen, lesen, ändern, löschen und ausgelöste Events'
					],
					[
						'`/api/v1/orgs/{id}/billing`',
						'Übersicht (Tarif, enthaltene Anfragen, Funktionsmatrix, Mehrverbrauch seit Monatsbeginn), `POST …/checkout`, `POST …/portal`, `GET …/invoices`, `PUT …/spend-cap` (Checkout, Portal und Ausgabenlimit brauchen die Inhaberrolle); Tarifkatalog und Funktionsmatrix unter `GET /api/v1/billing/plans`'
					]
				]
			},
			'Tarife: **Free** (0 €, 1 Website, 50.000 Anfragen im Monat, nur Überwachungsmodus), **Starter** (29 €, 3 Websites, 500.000, Durchsetzen, Analytics-Exporte, Alarme), **Growth** (149 €, 10 Websites, 5 Mio., Pay-per-Crawl-Beta, Benchmarks und Empfehlungen), **Agency** (ab 399 €, unbegrenzt viele Websites, ab 15 Mio., Portfolio und White-Label-Berichte). Eine Anfrage ist eine klassifizierte Anfrage (eine Entscheidung). Mehrverbrauch kostet in bezahlten Tarifen 12 € je weitere 1 Mio. Anfragen, anteilig, fail-open: nie eine Abschaltung. Pay-per-Crawl behält 15 % Provision auf abgerechnete Gebühren (die Abrechnung läuft noch nicht).',
			'Ein Aufruf, der einen höheren Tarif braucht, antwortet mit **402** und `{"detail": {"error": "plan_required", "feature", "plan", "required_plan", "message", "upgrade_url"}}`, zum Beispiel beim Veröffentlichen einer `enforce`-Richtlinie im Free-Tarif oder bei `GET /api/v1/portfolio` unterhalb von Agency. `upgrade_url` ist die Abrechnungsseite, die den Checkout dieses Tarifs öffnet.'
		]
	},
	{
		heading: 'Dashboard-Statistiken',
		blocks: [
			'Das Dashboard liest flache Endpunkte unter `/api/v1` (alle `GET`, sofern nicht anders angegeben, `range` ∈ `1h|24h|7d|30d`). Bei mehreren Websites übergeben Sie `?site=<id>`; ohne wählt die Control Plane eine Standard-Website.',
			[
				'`/sites` – sichtbare Websites',
				'`/portfolio` – jede Website der Organisation(en) des Aufrufers in einer Antwort, mit Änderungen gegenüber dem vorigen Zeitraum (ohne `?site=`)',
				'`/stats/overview`, `/stats/verdicts`, `/stats/classification` – Kennzahlen und Reihen je Klasse',
				'`/stats/http`, `/stats/routes`, `/stats/scores` – Mischung aus Methode, Status und Modus, Klassen je Route, Verteilung der Scores',
				'`/stats/geo`, `/stats/asns`, `/stats/ja4` – Aufschlüsselung nach Metadaten',
				'`/stats/most-scraped` – die Routen, die automatisierter Traffic am häufigsten abruft',
				'`/visibility` – Familien von KI-Crawlern, was KI liest, blockierte, aber wertvolle Crawler und Besuche, die KI-Assistenten vermittelt haben',
				'`/families`, `/families/recent`, `/traffic`, `/routes/observed`',
				'`/policy` (GET und PUT) – die kompilierte Richtlinie; PUT prüft, kompiliert und versioniert sie'
			]
		]
	},
	{
		heading: 'Metriken',
		blocks: [
			'`GET /metrics` an der Control Plane liefert Prometheus-Text. Die Ergebnisse werden 30 s gecacht.',
			{
				head: ['Metrik', 'Bedeutung'],
				rows: [
					[
						'`fencepost_decisions_total{site,name}`',
						'Entscheidungen je Website, aus der stündlichen Nutzung'
					],
					['`fencepost_blocked_total{site,name}`', 'blockierte Anfragen je Website'],
					['`fencepost_sites_total`', 'eingerichtete Websites'],
					[
						'`fencepost_events_ingested_total`',
						'in der letzten Stunde gespeicherte Events – fehlt, wenn ClickHouse nicht da ist, statt als null gemeldet zu werden'
					],
					['`fencepost_control_uptime_seconds`', 'Laufzeit des Control-Plane-Prozesses']
				]
			},
			null,
			'Setzen Sie `FENCEPOST_METRICS_TOKEN`, um für `/metrics` `Authorization: Bearer <token>` zu verlangen; ohne ist es nicht geschützt (in Ordnung innerhalb eines privaten Netzes). `FENCEPOST_METRICS_ENABLED=0` schaltet es ab.'
		]
	},
	{
		heading: 'Health',
		blocks: [
			'Beide Dienste haben eine ungeschützte Lebendprüfung: `GET /healthz` an der Control Plane und an der Decision-API. Die [Statusseite](/status) fragt sie ab, wenn sie eingerichtet ist.'
		]
	}
];
