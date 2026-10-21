import type { PageText } from './text';

export const connectivityDe: PageText = [
	{
		heading: 'Wer mit wem spricht',
		blocks: [
			'Fencepost besteht aus drei eigenständig deploybaren Diensten und einer Browser-App rund um Ihre eigenen Server. Ihre Besucher berühren Fencepost nie; das tun nur das SDK Ihrer App und das Dashboard, und die sprechen mit unterschiedlichen Diensten und unterschiedlichen Zugangsdaten.',
			{
				alt: 'Verbindungen zwischen einem Besucher, Ihrer App mit dem SDK, der Decision-API, der Control Plane, dem Dashboard und den Datenspeichern',
				caption:
					'Durchgezogene Pfeile sind Aufrufe von Server zu Server, die ein Geheimnis tragen (einen SDK-Schlüssel, ein Lizenz-JWT oder das interne Token). Gestrichelte Pfeile kommen aus einem Browser. Die Ports sind die des Labors; in Produktion steht jeder Dienst hinter seinem eigenen Hostnamen.'
			},
			'Dieselben Verbindungen in Worten:',
			[
				'**Besucher → Ihre App.** Normaler Web-Traffic. Fencepost ist weder Proxy noch CDN; es sieht die Metadaten einer Anfrage, nie die Anfrage selbst ([Datenschutz & Daten](/docs/privacy#metadata-only)).',
				'**Ihre App (SDK) → Decide.** Von Server zu Server, ausgehendes HTTPS. `GET /v1/license` tauscht den geheimen Schlüssel gegen ein JWT für 24 h; `POST /v1/decide`, `GET /v1/tables/{version}` und `POST /v1/events` verwenden das JWT. Der Schlüssel verlässt Ihren Server nie und erreicht nie einen Browser.',
				'**Decide → Control Plane.** `GET /internal/v1/entitlements` (Schlüssel → Website, Tarif, Status, Region), `GET /internal/v1/policies/{site}` (die kompilierte Richtlinie), `POST /internal/v1/usage` und `POST /internal/v1/heartbeats` (wann das SDK jeder Website zuletzt aufgerufen hat, etwa einmal pro Minute). Authentifiziert mit `X-Internal-Token`; der zu prüfende geheime Schlüssel reist im Header `X-Fencepost-Key`, nie in der URL.',
				'**Decide → Datenspeicher.** Redis für Ratenzähler, Verhaltens- und JA4-Zustand, die Messung und die nur gelesenen Reputationsschlüssel; ClickHouse und/oder ein Kafka-Topic für Events, ein Ziel je Datenregion; der Scorer liest das Topic, schreibt in ClickHouse und legt die Reputation `fp:rep:*` zurück in Redis.',
				'**Dashboard-SPA → Control Plane.** Aus dem Browser des Benutzers zu `PUBLIC_CONTROL_URL`: `/auth/*` für Anmeldung und Sitzungen, `/api/v1/*` für alles andere, mit dem Sitzungs-Cookie und einem CSRF-Token, unter CORS. Die Statusseite fragt außerdem `GET /healthz` beider Dienste ab.',
				'**Control Plane → Datenspeicher.** Postgres für Organisationen, Websites, Schlüssel, Richtlinien, Sitzungen und Nutzung; ClickHouse (je Region) für Statistiken und Events, nur lesend; Redis optional für Ratenzähler, die sich mehrere Repliken teilen.'
			],
			{
				head: ['Verbindung', 'Adresse', 'Zugangsdaten', 'Labor (`sim/`)'],
				rows: [
					[
						'SDK → Decide',
						'`FENCEPOST_API_URL`, Standard `https://api.fencepost.dev` (Python: `api_url`, Standard `https://decide.fencepost.dev`)',
						'geheimer Schlüssel bei `/v1/license`; sonst das Lizenz-JWT',
						'`http://localhost:8100` (Container `:8080`)'
					],
					[
						'Decide → Control',
						'`CONTROL_URL` (nicht gesetzt = Entwicklungsmodus mit den festen Schlüsseln `fp_test_dev` / `fp_live_dev` und eingebauten Richtlinien)',
						'`X-Internal-Token` = `INTERNAL_TOKEN` = `FENCEPOST_INTERNAL_TOKEN`',
						'`http://control:8000`'
					],
					[
						'Dashboard → Control',
						'`PUBLIC_CONTROL_URL`, beim Build in die SPA eingebaut; nicht gesetzt = der eingebaute Mock der SPA',
						'Sitzungs-Cookie + `X-CSRF-Token` oder `Authorization: Bearer fp_mgmt_…`',
						'`http://localhost:8080` → `http://localhost:8000`'
					],
					[
						'Statusseite → Decide, Control',
						'`PUBLIC_DECIDE_URL`, `PUBLIC_CONTROL_URL`',
						'keine (nur `/healthz`)',
						'`http://localhost:8100`, `:8000`'
					],
					[
						'Decide → Redis / ClickHouse / Kafka',
						'`REDIS_URL`, `CLICKHOUSE_URL[_EU|_US]`, `KAFKA_BROKERS` + `KAFKA_TOPIC[_EU|_US]`, `EVENTS_SINK`',
						'in der URL',
						'`redis:6379`, `clickhouse:8123`, `clickhouse-us:8123`, `redpanda:9092`'
					],
					[
						'Control → Postgres / ClickHouse / Redis',
						'`FENCEPOST_DATABASE_URL`, `FENCEPOST_CLICKHOUSE_URL[_EU|_US]`, `FENCEPOST_REDIS_URL`',
						'in der URL',
						'`postgres:5432`, `clickhouse:8123`, `redis:6379`'
					],
					[
						'Scorer → Kafka / ClickHouse / Redis',
						'`KAFKA_BROKERS`, `CLICKHOUSE_URL`, `REDIS_URL`, ein Scorer je `REGION`',
						'in der URL',
						'`/healthz` und `/metrics` auf `:9100`'
					]
				]
			},
			{
				note: 'Decide sendet CORS-Header nur bei `/healthz` (`Access-Control-Allow-Origin: *`, keine Daten, keine Zugangsdaten). Jede andere Decide-Route ist bewusst nur von Server zu Server: Ein Browser kann `/v1/decide` nicht aufrufen, und der SDK-Schlüssel darf nie an einen ausgeliefert werden.'
			}
		]
	},
	{
		heading: 'Decision-API: Konventionen',
		blocks: [
			'Vier Routen plus `/healthz`, alle JSON, alle unter `/v1`. Authentifiziert wird mit `Authorization: Bearer …`: der geheime Schlüssel (`fp_live_…` / `fp_test_…`) bei `/v1/license`, sonst das Lizenz-JWT. Ein fehlendes Token ergibt `401 {"error":"missing bearer token"}`, ein falsches oder abgelaufenes `401 {"error":"invalid license token"}`. Request-Bodys sind auf 64 KB (`/v1/decide`) und 4 MB (`/v1/events`) begrenzt. Der Server liest Header innerhalb von 5 s, einen Body innerhalb von 10 s, schreibt innerhalb von 15 s und hält ungenutzte Verbindungen 60 s offen.',
			{
				head: ['Route', 'Auth', 'Antworten'],
				rows: [
					[
						'`GET /healthz`',
						'keine',
						'`200 {"ok":true}`; die einzige Route mit CORS; wird nicht protokolliert'
					],
					[
						'`GET /v1/license`',
						'geheimer Schlüssel',
						'`200 {"jwt","tables"}`, `401`, `402`, `503`, `500`'
					],
					[
						'`POST /v1/decide`',
						'Lizenz-JWT',
						'`200` mit einer Entscheidung (auch wenn Decide fail-open entschieden hat), `400`, `401`'
					],
					[
						'`GET /v1/tables/{version}`',
						'Lizenz-JWT',
						'`200`, gzip-komprimiertes Tabellen-JSON, `X-Fencepost-Tables`'
					],
					['`POST /v1/events`', 'Lizenz-JWT', '`202` (eingereiht), `400`, `401`']
				]
			},
			'Setzen Sie `LOG_LEVEL=debug`, um je Anfrage eine Zeile zu protokollieren (`http` mit `method`, `path`, `status`, `dur_us`). Die Felder der Antwort beschreibt [So funktioniert die Erkennung](/docs/detection#the-score); hier geht es um das, was über die Leitung geht.'
		]
	},
	{
		heading: 'GET /v1/license',
		blocks: [
			'Prüft den Schlüssel und stellt ein HS256-Lizenz-JWT aus, **24 Stunden** gültig, signiert mit `FENCEPOST_JWT_SECRET`. Mit gesetztem `CONTROL_URL` fragt Decide `GET /internal/v1/entitlements` und cacht die Antwort 60 s, positive wie negative, aber nie einen vorübergehenden Fehler der Gegenseite. Ohne `CONTROL_URL` (Entwicklungsmodus) gelten nur `fp_test_dev` und `fp_live_dev`, beide für `site_dev` im Growth-Tarif.',
			{
				head: ['Status', 'Body', 'Bedeutung'],
				rows: [
					[
						'`200`',
						'`{"jwt": "…", "tables": "v…"}`',
						'`tables` ist die Version der Bot-Tabellen, die Decide gerade ausliefert; abrufbar mit `GET /v1/tables/{version}`'
					],
					[
						'`401`',
						'`{"error":"missing secret key"}` / `{"error":"invalid key"}`',
						'kein Bearer oder ein Token, das nicht mit `fp_live_` / `fp_test_` beginnt (im Entwicklungsmodus: nicht einer der zwei Entwicklungsschlüssel)'
					],
					[
						'`402`',
						'`{"error":"subscription inactive"}`',
						'die Control Plane antwortete mit 404 (unbekannter oder abgelaufener Schlüssel, etwa nach den 24 h Übergangszeit einer Erneuerung) oder 402 (Website gesperrt), oder der `status` der Website ist nicht `active`. Die SDKs werden dann zu einem wirkungslosen Durchreicher'
					],
					[
						'`503`',
						'`{"error":"entitlements unavailable"}`',
						'die Control Plane antwortete nicht, mit 5xx, mit einem kaputten Body oder lehnte das interne Token ab (`internal token rejected` im Log von Decide)'
					],
					[
						'`500`',
						'`{"error":"could not issue license"}`',
						'das Signieren schlug fehl (ein leeres Geheimnis)'
					]
				]
			},
			'JWT-Claims: `site`, `plan`, `quota` (enthaltene Entscheidungen im Monat), `tables`, `region` (`eu` oder `us`; ein Token ohne bedeutet `eu`), `iss: fencepost-decide`, `sub` (die Website), `iat`, `exp`. Die SDKs lesen `exp` lokal, um zu wissen, wann eine gecachte Lizenz abläuft, und erneuern alle 6 h; eine falsch gehende Uhr auf Ihrem Server verschiebt beides ([Uhren](#dns-tls-and-clocks)).'
		]
	},
	{
		heading: 'POST /v1/decide',
		blocks: [
			'Bewertet eine Anfrage und wendet die Richtlinie der Website an. Die Website kommt aus dem JWT; das Feld `site` im Body ist nur eine Angabe. Belege tragen nur `ip`, `method`, `path`, `ua` und `hdr`; alles andere ist optional und neutral, wenn es fehlt.',
			{ codeTitle: 'Request-Body' },
			{
				head: ['Feld', 'Typ', 'Bedeutung'],
				rows: [
					['`ip`', 'String', 'die Client-Adresse; eine ungültige liefert einfach keinen IP-Beleg'],
					[
						'`method`, `path`',
						'String',
						'`path` wird **ohne** Query-String mit Routenregeln, Honeypots und Challenge-Routen abgeglichen, `/pricing?ref=x` passt also zu einer Regel für `/pricing`; senden Sie die Query trotzdem für Web Bot Auth'
					],
					[
						'`ua`',
						'String',
						'User-Agent, abgeglichen mit den Bot-Tabellen (das längste Token gewinnt)'
					],
					[
						'`hdr`',
						'`[[name, value], …]`',
						'die vom SDK ausgewählten Header in fester Reihenfolge (`accept*`, `referer`, `sec-fetch-*`, die `signature*`-Header, `crawler-max-price` / `crawler-exact-price`); Namen werden auf dem Server kleingeschrieben'
					],
					[
						'`ja4`',
						'String oder null',
						'TLS-Fingerprint, falls Ihr Edge einen berechnet ([JA4](/docs/detection#ja4))'
					],
					[
						'`tok`',
						'String oder null',
						'das Challenge-Token `_fencepost` des Besuchers ([Client-Challenge](/docs/detection#challenge))'
					],
					[
						'`authority`, `scheme`',
						'String, optional',
						'der `Host`, den Ihr Server gesehen hat, und das Schema (Standard `https`); ohne `authority` lässt sich keine Web-Bot-Auth-Signatur prüfen'
					],
					[
						'`h2`',
						'String, optional',
						'HTTP/2-Fingerprint im Akamai-Format; `*` markiert Teile, die eine Erfassung nicht sehen konnte ([HTTP/2-Fingerprint](/docs/detection#http2))'
					]
				]
			},
			{
				head: ['Feld der Antwort', 'Typ', 'Bedeutung'],
				rows: [
					[
						'`verdict`',
						'`allow` `limit` `cache` `tarpit` `block`',
						'nie etwas anderes; eine Zahlungsforderung bei Pay-per-Crawl ist `block` + `status` 402'
					],
					[
						'`score`, `family`, `verified`',
						'Ganzzahl 0–100, String, Bool',
						'`family` ist `operator:bot`, `spoofed:<claimed>` oder `unknown`'
					],
					[
						'`ttl`',
						'Ganzzahl in Sekunden',
						'wie lange das SDK diese Entscheidung je IP, UA, Methode und Pfad cachen darf: 60, oder 0 bei Charge-Entscheidungen (nie gecacht)'
					],
					[
						'`reason`',
						'String',
						'`policy:<rule>` (z. B. `policy:route:/blog/*:ai_training`, `policy:default:unknown`), `allowlist:…` oder `error:<cause>`, wenn Decide fail-open entschieden hat; Charge-Entscheidungen hängen `;charge:<outcome>` an'
					],
					[
						'`status`',
						'Ganzzahl',
						'der HTTP-Status, den das SDK senden soll: 200 für allow / cache / tarpit, 429 limit, 403 block, 402 Zahlungsforderung; **im Überwachungsmodus auf 200 gesetzt**'
					],
					[
						'`mode`',
						'`monitor` / `enforce`',
						'der Modus der passenden Routenregel, sonst der Standard der Website; das SDK folgt ihm ([Bedeutung des Modus](#mode-semantics))'
					],
					[
						'`challenge_required`, `challenge`, `challenge_difficulty`',
						'Bool, String, Ganzzahl (optional)',
						'die Proof-of-Work-Seite bei HTML-Navigationen ausliefern; das Token ist an das /24 bzw. /48 gebunden und hält 30 Minuten'
					],
					[
						'`headers`, `body`, `charged`, `charge`',
						'Map, String, Bool, Objekt (optional)',
						'Pay-per-Crawl (Beta): zu setzende Antwort-Header (nur Namen, die `^crawler-[a-z0-9-]{1,48}$` entsprechen), die Erklärung zur 402 und `charge: {outcome, price_usd, currency, offer_usd?, beta: true}` ([Node-SDK](/docs/nextjs#pay-per-crawl))'
					]
				]
			},
			'Status: `200` für jede Entscheidung, auch eine fail-open-Entscheidung (`{"verdict":"allow","reason":"error:panic"}`, `mode: monitor`, Status 200); `400 {"error":"bad request body"}` bei nicht lesbarem JSON oder einem Body über 64 KB; `401` bei fehlendem oder ungültigem JWT. Auf dieser Route antwortet Decide nie mit 5xx. Die Rundreise im Entwicklungsmodus aus der README von Decide:',
			null,
			'Budget: Eine Entscheidung wartet höchstens `REDIS_HOT_PATH_TIMEOUT` (standardmäßig 10 ms) auf Redis; ein Speicher, der nicht geantwortet hat, liefert kein Signal. Die SDKs geben den ganzen Aufruf samt Netzwerk nach **25 ms** auf, also betreiben Sie Decide nahe an Ihrer App.'
		]
	},
	{
		heading: 'GET /v1/tables/{version}',
		blocks: [
			'Die Bot-Tabellen für den Fast Path des SDK, gzip-komprimiert (`Content-Encoding: gzip`). Decide liefert immer seinen **aktuellen** Stand und nennt ihn in `X-Fencepost-Tables`; fragen Sie nach `current` oder einer beliebigen Version. Ist die angefragte Version nicht die ausgelieferte, trägt die Antwort zusätzlich `X-Fencepost-Tables-Requested` mit Ihrem Wert, damit ein Client erkennt, dass sich die Tabellen unter ihm geändert haben. Die Datei wird bei `SIGHUP` oder geänderter mtime neu geladen (alle 60 s geprüft); eine kaputte Datei ersetzt nie einen funktionierenden Stand.'
		]
	},
	{
		heading: 'POST /v1/events',
		blocks: [
			'Analysedaten nebenher. Der Body ist der SDK-Umschlag `{"events":[…]}`, ein reines JSON-Array oder ein einzelnes Zeilenobjekt. Der Handler antwortet sofort mit `202` und reiht die Zeilen ein (8.192 je Ziel; ein Überlauf wird verworfen und gezählt); danach schreibt das Ziel sie in ClickHouse (Tabelle `events`, asynchrones Insert), veröffentlicht sie in Kafka oder beides, je nach `EVENTS_SINK`, immer in den Speicher der Datenregion der Website. `400 {"error":"bad json"}` / `{"error":"bad event batch"}` bei einem kaputten Body.',
			'Jede Zeile wird zuerst vereinheitlicht: `site_id` wird mit der Website der Lizenz überschrieben, die IP wird zum /24- bzw. /48-Präfix, der User-Agent zu einem Hash, `sample_rate` wird auf 1..1000 begrenzt. Die vollständige Zuordnung steht unter [Datenschutz & Daten](/docs/privacy#event-rows). Nichts auf dieser Route wird von den SDKs wiederholt: Ein fehlgeschlagenes Bündel ist verloren.'
		]
	},
	{
		heading: 'Verhalten der SDKs bei Fehlern',
		blocks: [
			'Jedes SDK folgt derselben Regel: **nie die Anfrage scheitern lassen.** Die passende Zeile sagt, was Sie sehen werden.',
			{
				head: ['was passiert', 'was das SDK tut', 'was Sie sehen'],
				rows: [
					[
						'`/v1/decide` braucht länger als 25 ms, oder die Verbindung scheitert',
						'bricht ab und wendet `onError` an: `allow` (Standard) oder `allow-flagged`',
						'die Anfrage geht durch; mit `allow-flagged` trägt sie `X-Fencepost-Flagged: 1`; der Modus der Entscheidung ist die SDK-Option `mode`'
					],
					[
						'`/v1/decide` antwortet 400, 401 oder 5xx',
						'behandelt es als Fehler: fail-open wie oben',
						'geht durch; nichts wird gecacht'
					],
					[
						'`/v1/decide` antwortet 200 mit einer unbekannten Entscheidung',
						'Node und Go lassen durch (fail-open); Python reicht die Entscheidung weiter',
						'geht durch (Node, Go)'
					],
					[
						'`/v1/license` antwortet 402',
						'wird zum wirkungslosen **Durchreicher**, stündlich eine Warnung; verwirft die eingereihten Events (ohne JWT lassen sie sich nicht senden)',
						'`[fencepost] license check returned 402 (payment required); SDK is now a no-op (fail-open)` in Ihren Logs, nichts im Dashboard'
					],
					[
						'`/v1/license` antwortet 401, 503 oder etwas anderes als 200',
						'behält die gecachte Lizenz und die Tabellen (Node lädt außerdem `cachePath` von der Platte neu) und versucht es bei der nächsten Erneuerung wieder',
						'die Filterung läuft weiter, bis das gecachte JWT abläuft (24 h); danach wird das SDK wirkungslos, mit stündlicher Warnung'
					],
					[
						'die API ist beim Start nicht erreichbar',
						'Node, Go, Ruby und PHP lassen die ersten Anfragen höchstens 500 ms (den Ready-Timeout) auf eine Lizenz warten und dann durch; Python lässt sofort durch',
						'ein kurzer Schwall ungefilterter Anfragen; das SDK versucht es bei jeder Erneuerung (6 h) und jedem Neustart wieder'
					],
					[
						'`/v1/tables` scheitert',
						'behält die vorigen Tabellen oder läuft ohne Fast Path',
						'jede Anfrage geht an `/v1/decide`; die Entscheidungen bleiben gleich'
					],
					[
						'die Tabellenversion in der Lizenz weicht von der ab, die Decide ausliefert',
						'nutzt, was es bekommen hat (`X-Fencepost-Tables`)',
						'nichts; der Fast Path nutzt den aktuellen Stand von Decide'
					],
					[
						'`/v1/events` scheitert oder ist langsam',
						'verwirft das Bündel; wiederholt nie, blockiert nie eine Anfrage',
						'Lücken in der Traffic-Ansicht; die Nutzungszähler sind nicht betroffen (sie kommen aus der Messung von Decide)'
					]
				]
			},
			'Entscheidungen werden je IP, User-Agent, Methode und normalisiertem Pfad für die `ttl` der Antwort gecacht (begrenzt auf 10.000 Einträge), eine im Dashboard umgestellte Route wirkt also innerhalb der Aktualisierung der Richtlinie (60 s) plus Cache (60 s). Der Notschalter ist lokal: `mode: "off"` macht gar keine API-Aufrufe. Details je SDK: [Node](/docs/nextjs#fail-open-guarantees), [Python](/docs/fastapi#the-one-rule), [Go](/docs/go#fail-open-guarantees), [Ruby](/docs/ruby), [PHP](/docs/php), [Cloudflare Worker](/docs/cloudflare-worker#fail-open-guarantee).'
		]
	},
	{
		heading: 'Bedeutung des Modus',
		blocks: [
			[
				'**Der `mode` der Entscheidung gewinnt.** Er ist der Modus der passenden Routenregel, sonst der `default_mode` der Richtlinie, beides im Dashboard eingestellt. Bei `monitor` setzt Decide `status` schon auf 200, und das SDK protokolliert die Entscheidung, ohne sie umzusetzen.',
				'**Die SDK-Option `mode` ist nur ein Standard** für Entscheidungen ohne Modus: Fast-Path-Entscheidungen (lokal aus den Tabellen), fail-open-Entscheidungen und, in Node, gecachte Entscheidungen ohne Modus.',
				'**`off` ist der lokale Notschalter.** Kein Lizenzabruf, keine Decide-Aufrufe, keine Events, keine Header, egal was die Richtlinie sagt. Verbinden Sie ihn mit `FENCEPOST_MODE`, damit ein Neustart genügt.',
				'Ohne kompilierte Richtlinie in der Control Plane (`GET /internal/v1/policies/{site}` → 404 `No compiled policy for site`) nutzt Decide seinen eingebauten Standard: überall Überwachen, `/blog/*` gegen `ai_training` durchgesetzt.'
			],
			'Gruppen, Aktionen, Vorrang und Challenge beschreibt [Richtlinien](/docs/policies#monitor-vs-enforce).'
		]
	},
	{
		heading: 'Ausgehende Verbindungen, Origins und Cookies',
		blocks: [
			{
				head: ['wer', 'muss erreichen', 'Hinweise'],
				rows: [
					[
						'Ihre App-Server',
						'den Decide-Host, TCP 443 ausgehend',
						'nichts eingehend; kein Browser beteiligt; geben Sie den Host in Firewalls und Proxys für ausgehenden Verkehr frei. `cachePath` in Node und der Datei-Speicher in PHP schreiben nur auf die lokale Platte'
					],
					[
						'die Browser Ihrer Benutzer',
						'den Origin des Dashboards und `PUBLIC_CONTROL_URL`',
						'plus `PUBLIC_DECIDE_URL` für die Prüfung `/healthz` der Statusseite'
					],
					[
						'Decide',
						'`CONTROL_URL`, Redis, ClickHouse, Kafka, den OTLP-Collector',
						'und im Hintergrund die Schlüsselverzeichnisse von Web Bot Auth (`https://chatgpt.com` plus `WBA_EXTRA_ORIGINS`), Timeout 2 s, nie auf dem heißen Pfad'
					],
					[
						'Control Plane',
						'Postgres, ClickHouse, Redis (optional)',
						'und, wenn eingerichtet, GitHub (OAuth), Stripe, die Hosts der Slack-Webhooks, den OTLP-Collector und den E-Mail-Anbieter. Für den SDK-Pfad wird nichts davon gebraucht'
					],
					['Scorer', 'Kafka, ClickHouse, Redis', 'eine Instanz je Datenregion']
				]
			},
			'**CORS.** Die Control Plane lässt genau die Origins aus `FENCEPOST_CORS_ORIGINS` zu (kommagetrennt, Schema + Host + Port, Standard `http://localhost:5173,http://localhost:8080`), mit Zugangsdaten. Die CORS-Middleware läuft zuerst, daher trägt selbst ein 401 die Header; fehlt der Header an einer Fehlerantwort, ist der Origin nicht eingetragen. Vertrauenswürdige Origins für CSRF sind die CORS-Liste plus `FENCEPOST_DASHBOARD_URL` und `FENCEPOST_BASE_URL`.',
			'**Cookies.** `fp_session` (HttpOnly), `fp_csrf` (absichtlich für JavaScript lesbar), `fp_mfa` (HttpOnly, 5 Minuten) und `fp_next` (die Rundreise zu GitHub): `Path=/`, kein `Domain`, `SameSite=Lax`. Mit `FENCEPOST_ENVIRONMENT=production` sind sie außerdem `Secure` und heißen `__Host-fp_session` usw., was https verlangt und `Domain` verbietet; ein Cookie gilt also nie über Subdomains hinweg. Ein Dashboard auf einem anderen Origin muss daher auf derselben Website wie die Control Plane liegen (`app.example.com` + `api.example.com`), damit der Browser das Cookie mit `credentials: "include"` sendet, und es kann `fp_csrf` nicht lesen: Die SPA nimmt das Token aus `csrf_token` in `/auth/me`, `/auth/verify`, `/auth/mfa/verify` oder `GET /auth/csrf`.',
			'**CSRF.** Jedes `POST`/`PUT`/`PATCH`/`DELETE` mit Sitzungs-Cookie muss von einem vertrauenswürdigen `Origin` kommen (ohne einen wird `Sec-Fetch-Site: cross-site` abgelehnt) und `X-CSRF-Token` zurückgeben; eine Ablehnung ist `403 {"code":"csrf"}`. Aufrufe mit Bearer-Token, `/internal/*`, der Stripe-Webhook und die Slack-Endpunkte sind ausgenommen; die Anmeldeschritte bekommen nur die Prüfung des Origins.'
		]
	},
	{
		heading: 'DNS, TLS und Uhren',
		blocks: [
			[
				'**TLS.** Die SDKs nutzen standardmäßig `https://`; die TLS-Terminierung vor Decide und der Control Plane ist Deployment-Konfiguration, nicht im Repository ([Vertrauen & Sicherheit](/docs/trust#encryption)). Das Labor läuft mit einfachem http auf localhost.',
				'**Hostnamen.** Die SDKs lösen den Decide-Host bei jeder Verbindung über den HTTP-Client der Plattform auf; Decide löst `CONTROL_URL` genauso auf. Fencepost selbst pinnt oder cacht nichts davon.',
				'**Uhren sind an vier Stellen wichtig.** Decide prüft das `exp` des JWT (24 h), und das SDK liest es, um Erneuerungen zu planen: Eine Serveruhr, die einen Tag falsch geht, lässt frische Lizenzen abgelaufen aussehen (`401 invalid license token`) oder abgelaufene gültig. Web Bot Auth akzeptiert `created` höchstens 60 s in der Zukunft und bis zu 5 Minuten alt. Challenge-Tokens halten 30 Minuten. Sitzungen und Anmeldelinks sind mit Zeitstempeln signiert (14 Tage, 15 Minuten). Halten Sie jeden Host per NTP synchron.'
			]
		]
	},
	{
		heading: 'Proxys und weitergeleitete Header',
		blocks: [
			'Die Erkennung hängt an der **echten Client-IP**: Der Fast Path prüft sie gegen die veröffentlichten Bereiche eines Crawlers. `X-Forwarded-For` bestimmt der Client: Jeder Proxy hängt die Adresse an, die er gesehen hat, daher sind nur die Einträge Ihrer eigenen Proxys vertrauenswürdig, und die stehen rechts. Jedes SDK nimmt eine Liste **vertrauter Proxys** mit derselben Bedeutung (`trustedProxies` in Node und PHP, `trusted_proxies` in Python und Ruby, `TrustedProxies` in Go).',
			{
				head: ['Eintrag', 'bedeutet'],
				rows: [
					[
						'ein CIDR oder eine Adresse: `10.0.0.0/8`, `2001:db8::/32`, `198.51.100.7`',
						'dieser Bereich ist ein vertrauter Proxy'
					],
					['`loopback`', '`127.0.0.0/8`, `::1/128`'],
					[
						'`private`',
						'`10/8`, `172.16/12`, `192.168/16`, `100.64/10`, `169.254/16`, `fc00::/7`, `fe80::/10`'
					],
					[
						'`cloudflare`',
						'der Plattform-Header `CF-Connecting-IP` ist der Client, wenn die Verbindung aus den veröffentlichten Bereichen von Cloudflare kommt'
					],
					[
						'`vercel`',
						'`X-Vercel-Forwarded-For` ist der Client (Vercel veröffentlicht keine Proxy-Bereiche: nur ohne Socket-Adresse oder über einen vertrauten Proxy)'
					],
					[
						'`fly`',
						'`Fly-Client-IP` ist der Client, aus dem privaten Netz von Fly (`172.16.0.0/12`, `fdaa::/16`)'
					],
					[
						'`netlify`',
						'`X-Nf-Client-Connection-Ip` ist der Client (keine veröffentlichten Bereiche: wie bei Vercel)'
					]
				]
			},
			[
				'Nichts eingerichtet: Die Gegenstelle (die Socket-Adresse) ist der Client, und **kein Header wird gelesen**, weder `X-Forwarded-For` noch ein Plattform-Header.',
				'Ein eingerichteter Plattform-Header mit genau einer gültigen Adresse gewinnt (der zuerst eingerichtete zuerst), aber nur, wenn die Gegenstelle in den veröffentlichten Bereichen der Plattform liegt, selbst ein vertrauter Proxy ist oder es keine Socket-Adresse gibt (Edge- und Serverless-Laufzeiten). Jeder andere, der den Origin direkt erreicht, könnte den Header setzen.',
				'Eine Gegenstelle (die Socket-Adresse) außerhalb der vertrauten Bereiche ist der Client; ihr `X-Forwarded-For` wird ignoriert.',
				'Sonst wird `X-Forwarded-For` (jeder solche Header, der Reihe nach) **von rechts** gelesen: Die erste Adresse außerhalb der vertrauten Bereiche ist der Client. Ein kaputter oder leerer Eintrag beendet die Suche am nächsten vertrauten Hop; sind alle Hops vertraut, ist der linke Eintrag der Client.',
				'Eine unbekannte Gegenstelle (die Next.js-Middleware hat keine Socket-Adresse; ein Unix-Socket ist keine Adresse) gilt als vertraut: Die Suche beginnt beim rechten Eintrag.',
				'Adressen verlieren umgebende Leerzeichen, Klammern, einen Port und eine IPv6-Zone; IPv6 wird kleingeschrieben, und `::ffff:a.b.c.d` wird zu `a.b.c.d`. Unbekannte Voreinstellungen und ungültige CIDRs werden beim Start mit einer Warnung ignoriert; `[]` vertraut niemandem (immer die Gegenstelle).'
			],
			'Die Regeln legt eine Datei fest, `packages/testdata/client-ip.json`, die die Testsuite jedes SDK ausführt (Voreinstellungen eingeschlossen), damit die Sprachen nicht auseinanderlaufen. Die Quellbereiche der Plattformen liegen als Daten daneben (`packages/testdata/platform-ranges.json`; wie man sie aktualisiert, steht in der README des Ordners); jedes SDK enthält dieselbe Tabelle, und seine Tests prüfen sie.',
			{
				head: ['SDK', 'Option', 'nicht gesetzt (der Standard, eine Warnung)'],
				rows: [
					[
						'Node',
						'`trustedProxies: ["loopback"]`',
						'nur die übergebene `ip` (die Socket-Adresse)'
					],
					[
						'Next.js-Adapter',
						'`trustedProxies: ["vercel"]`',
						'`vercel` auf Vercel (`VERCEL=1`), `netlify` auf Netlify (`NETLIFY=true` oder dessen Edge-Laufzeit); sonst keine Client-IP und eine Warnung'
					],
					['Python (ASGI)', '`trusted_proxies=["loopback"]`', 'nur der ASGI-`client`'],
					[
						'Go',
						'`TrustedProxies: []string{"private"}`',
						'nur `r.RemoteAddr`; veraltet `TrustProxy: true` = `loopback` + `private`'
					],
					[
						'Ruby (Rack)',
						'`trusted_proxies: ["loopback"]`',
						'nur `REMOTE_ADDR`; veraltet `trust_proxy: true` = `loopback` + `private`'
					],
					[
						'PHP',
						"`'trustedProxies' => ['private']`",
						'nur `REMOTE_ADDR`; veraltet `trustProxy: true` = `loopback` + `private`'
					],
					[
						'Cloudflare Worker',
						'(eingebaut: `cloudflare`)',
						'nur `cf-connecting-ip`, nie `X-Forwarded-For`'
					]
				]
			},
			{
				note: '**Geändertes Verhalten.** Ohne Einstellung für vertraute Proxys nimmt jedes SDK jetzt nur die Socket-Adresse. Bisher nahmen Node (ohne `ip`), der Next.js-Adapter und Python den **linken** Eintrag von `X-Forwarded-For`, den jeder Client setzen kann, die veralteten Schalter `TrustProxy` / `trust_proxy` / `trustProxy` ebenso, und Plattform-Header galten von jeder Gegenstelle. Hinter einem Proxy oder CDN richten Sie die vertrauten Proxys ein, sonst sieht das SDK für jeden Besucher die Adresse Ihres Proxys. Jedes SDK schreibt je Instanz eine Warnung, wenn eine Anfrage `X-Forwarded-For` mitbringt und nichts eingerichtet ist. Das Install-Testbed setzt absichtlich `0.0.0.0/0` und `::/0`, damit seine simulierten Besucher ihre Adressen wählen können; übernehmen Sie das nie.'
			},
			[
				'**HTTP/2-Fingerprint.** Middleware in der Anwendung sieht nie HTTP/2-Frames, daher kommt der Fingerprint aus einem Header eines vorgeschalteten Proxys, standardmäßig `x-h2-fingerprint` (nginx mit nginx-ssl-fingerprint: `proxy_set_header X-H2-Fingerprint $http2_fingerprint;`). Der Proxy muss den Header **überschreiben**, sonst können Clients ihn setzen. Node erfasst auf `node:http2` selbst einen Teil-Fingerprint, aber nur, wenn die Anfrage keinen der Header `x-forwarded-for`, `forwarded`, `via` oder `x-real-ip` trägt. Details: [HTTP/2-Fingerprint](/docs/detection#http2).',
				'**Web Bot Auth** signiert `@authority`: Behalten Sie auf dem Weg zu Ihrer App den ursprünglichen `Host` und lassen Sie das SDK ihn als `authority` senden.',
				'**Ratenbegrenzungen der Control Plane** richten sich ebenfalls nach der Client-IP. Setzen Sie hinter einem Load Balancer `FENCEPOST_TRUSTED_PROXY_HOPS` auf die Zahl der Proxys, die an `X-Forwarded-For` anhängen (Standard 0 = die Socket-Adresse), sonst teilen sich alle Benutzer eine Grenze.'
			]
		]
	},
	{
		heading: 'Timeouts und Wiederholungen',
		blocks: [
			{
				head: ['Aufruf', 'Timeout', 'bei Fehler'],
				rows: [
					[
						'SDK → `POST /v1/decide`',
						'**25 ms** hart, samt Netzwerk (jedes SDK)',
						'keine Wiederholung; fail-open gemäß `onError`'
					],
					[
						'SDK → `GET /v1/license`, `GET /v1/tables`',
						'Python 5 s, Go 10 s, PHP der erste Abruf im Request innerhalb von `readyTimeoutMs` (500 ms), Node und Ruby der Standard des HTTP-Clients; die ersten Anfragen warten ≤ 500 ms auf die Start-Lizenz (nicht in Python)',
						'die gecachte Lizenz behalten; bei der nächsten Erneuerung (6 h) oder beim Neustart erneut versuchen'
					],
					[
						'SDK → `POST /v1/events`',
						'Bündel alle 5 s oder ab 50 Zeilen; Python 5 s, PHP ≤ 2 s nach dem Senden der Antwort, Node `keepalive` nebenher',
						'Bündel verworfen, nie wiederholt'
					],
					[
						'Decide → `/internal/v1/*`',
						'5 s',
						'Berechtigungen: `503` an das SDK, nichts gecacht; Richtlinien: die gecachte oder die Standard-Richtlinie weitere 60 s behalten, `policy: refresh failed` im Log'
					],
					[
						'Decide → Redis',
						'`REDIS_HOT_PATH_TIMEOUT` (10 ms) je Entscheidung; Verbindungsaufbau 1 s, Lesen/Schreiben 200 ms, eine Wiederholung',
						'der Detektor, der die Frist verpasst hat, liefert kein Signal; die Entscheidung kommt trotzdem'
					],
					[
						'Decide → ClickHouse (Events, Ledger)',
						'10 s je Bündel, asynchrones Insert',
						'`events: clickhouse insert failed/rejected`; das Bündel wird verworfen'
					],
					[
						'Decide → Verzeichnis von Web Bot Auth',
						'2 s, im Hintergrund',
						'die Anfrage wird ohne WBA bewertet; Fehler werden 5 min gecacht'
					],
					[
						'Control → ClickHouse',
						'je Abfrage',
						'der Endpunkt liefert seine Demodaten mit `"demo": true` und protokolliert `dashboard stats query failed`'
					],
					[
						'Dashboard → Control',
						'2,5 s je Aufruf',
						'die SPA greift für diesen Aufruf auf ihren festen Mock zurück'
					],
					[
						'Statusseite → `/healthz`',
						'5 s; über 1 s gilt als beeinträchtigt',
						'alle 30 s abgefragt; eine nicht gesetzte URL oder ein CORS-Fehler erscheint als unbekannt, nie als rot'
					]
				]
			}
		]
	},
	{
		heading: 'Caches und Aktualisierungsintervalle',
		blocks: [
			{
				head: ['was', 'wo', 'Lebensdauer'],
				rows: [
					[
						'Lizenz-JWT',
						'Arbeitsspeicher des SDK (+ `cachePath` / Datei-Speicher)',
						'24 h gültig; alle 6 h erneuert; bis `exp` behalten, wenn die API nicht erreichbar ist'
					],
					[
						'Schlüssel → Berechtigung',
						'Decide',
						'60 s, positiv und negativ; Fehler der Gegenseite werden nicht gecacht'
					],
					[
						'kompilierte Richtlinie',
						'Decide',
						'60 s, im Hintergrund erneuert, solange wird der alte Stand ausgeliefert; eine Änderung im Dashboard erreicht die Entscheidungen innerhalb von 60 s'
					],
					[
						'Entscheidung je IP, UA, Methode und Pfad',
						'SDK',
						'die `ttl` der Antwort (60 s; bei 0 und Charge-Entscheidungen nie); LRU mit 10.000 Einträgen'
					],
					[
						'Bot-Tabellen',
						'SDK (mit der Lizenz), Decide (Datei)',
						'SDK: mit jeder Lizenz neu geholt; Decide: `SIGHUP` oder mtime, alle 60 s geprüft'
					],
					[
						'Reputationsschlüssel `fp:rep:*`',
						'Redis (vom Scorer geschrieben), Decide im Prozess',
						'Halbwertszeit etwa 2 h, verfallen nach 6 h; Decide cacht Abfragen 60 s'
					],
					['Schlüssel von Web Bot Auth', 'Decide', '1 h; Fehler 5 min; höchstens 64 Origins'],
					[
						'Challenge-Token',
						'Cookie `_fencepost` des Besuchers',
						'30 Minuten, an das /24 bzw. /48 gebunden'
					],
					['`/metrics` der Control Plane', 'Control Plane', '30 s'],
					[
						'Auswahl der Website',
						'der Browser des Dashboard-Benutzers',
						'gemerkt; jeder API-Aufruf trägt `?site=<id>`'
					]
				]
			}
		]
	},
	{
		heading: 'Datenregionen',
		blocks: [
			'Jede Website hat eine Datenregion, `eu` (Standard) oder `us`. Die Control Plane liefert sie mit der Berechtigung, Decide signiert sie in das Lizenz-JWT, und jedes Event-Bündel und jede Ledger-Zeile geht nur an das Ziel dieser Region: `CLICKHOUSE_URL_EU` / `_US`, `KAFKA_TOPIC_EU` / `_US` und `REPUTATION_REDIS_URL_EU` / `_US` bei Decide, `FENCEPOST_CLICKHOUSE_URL_EU` / `_US` bei der Control Plane. Was wo gespeichert wird und was die Datenresidenz nicht abdeckt, steht unter [Datenschutz & Daten](/docs/privacy#region).',
			'Eine Region ohne eingerichtetes Ziel **verwirft** ihre Zeilen, statt sie anderswo hinzuschreiben: Decide zählt sie je Region (`Sink.RegionDropped()`) und warnt höchstens alle 10 s je Region, `events: no sink configured for data region, rows dropped (never written to another region)` mit `dropped_total`. Auf Seite der Control Plane liefert eine Region ohne Speicher für die Websites dieser Region Demodaten. Die Variablen aus der Zeit vor den Regionen (`CLICKHOUSE_URL`, `KAFKA_TOPIC`, `REDIS_URL`) bedienen weiter `eu`; `us` braucht eigene.'
		]
	},
	{
		heading: 'Health und Beobachtbarkeit',
		blocks: [
			{
				head: ['Prüfung', 'wo', 'Antwort'],
				rows: [
					[
						'Lebendprüfung von Decide',
						'`GET /healthz`',
						'`{"ok":true}`; CORS `*`; nicht protokolliert'
					],
					[
						'Lebendprüfung der Control Plane',
						'`GET /healthz`',
						'`{"ok":true,"service":"fencepost-control"}`'
					],
					[
						'Lebendprüfung des Scorers',
						'`GET /healthz` auf `METRICS_PORT` (9100)',
						'`{"ok":true}`'
					],
					[
						'Metriken der Control Plane',
						'`GET /metrics`',
						'Prometheus-Text, 30 s gecacht, optionales Bearer-Token: siehe [Management-API → Metriken](/docs/management-api#metrics)'
					],
					[
						'Metriken des Scorers',
						'`GET /metrics` auf `:9100`',
						'`fencepost_scorer_consumed_total`, `_inserted_total`, `_malformed_total`, `_reputation_keys_total`, `_reputation_publish_failures_total`, `_spilled_total`, `_dropped_total`'
					],
					[
						'Messung von Decide',
						'das Log und Redis `fp:meter:<site>:<hour>`',
						'je Website und Minute eine Zeile `metering` mit `decisions` und `by_verdict`; Decide hat keine Route `/metrics`'
					]
				]
			},
			'**Tracing** ist optionales OpenTelemetry über OTLP/HTTP. Decide: `OTEL_EXPORTER_OTLP_ENDPOINT` (Spans gehen an `<url>/v1/traces`), `OTEL_TRACES_SAMPLER_ARG` (Stichprobenrate der Wurzel, Standard `0.01`), `OTEL_RESOURCE_ATTRIBUTES`, `FENCEPOST_ENVIRONMENT` als `deployment.environment`; Spans `decide.evaluate`, `license.verify`, `tables.reload`, `events.ship`. Control Plane: `FENCEPOST_OTEL_ENDPOINT` und `FENCEPOST_OTEL_SAMPLE_RATIO` (Standard `1.0`), mit installiertem optionalem Extra `otel`. Nicht gesetzt heißt, der Exporter wird nie initialisiert. Das Labor bringt Jaeger auf `:16686` mit.',
			{
				head: ['Logzeile', 'von', 'Bedeutung'],
				rows: [
					[
						'`decide listening` mit den Booleans `control_url`, `redis`, `clickhouse`',
						'Decide (JSON, `slog`)',
						'welche Backends Decide beim Start gefunden hat; `false` bei `control_url` bedeutet Entwicklungsmodus'
					],
					[
						'`refusing to start with the shipped dev secrets`',
						'Decide / Control',
						'`FENCEPOST_ENVIRONMENT` ist nicht `dev`/`test`, während ein Geheimnis noch seinen Standardwert hat'
					],
					[
						'`redis: unreachable, using in-memory counters`',
						'Decide',
						'einmal beim Start geprüft; Zähler und Verhaltenszustand bleiben für diesen Prozess im Arbeitsspeicher'
					],
					[
						'`data regions with an event sink`',
						'Decide',
						'die Regionen, die Events speichern; eine Website in jeder anderen Region wird verworfen'
					],
					[
						'`policy: refreshed` / `policy: refresh failed, keeping cached/default`',
						'Decide',
						'der Abgleich der Richtlinie alle 60 s; `version` sagt, welcher kompilierte Stand gilt'
					],
					[
						'`license: entitlement check failed`',
						'Decide',
						'die Control Plane antwortete nicht oder lehnte das interne Token ab; das SDK bekam `503`'
					],
					[
						'`events: no sink configured for data region, rows dropped …`',
						'Decide',
						'siehe [Datenregionen](#regions); höchstens eine Zeile je 10 s und Region'
					],
					[
						'`events: buffered in memory ring`',
						'Decide',
						'kein ClickHouse eingerichtet: Zeilen bleiben nur im Arbeitsspeicher'
					],
					[
						'`events: clickhouse insert failed` / `rejected`',
						'Decide',
						'ClickHouse ist nicht erreichbar, hat keinen Speicher mehr oder das Schema passt nicht; das Bündel ist verloren'
					],
					[
						'`decide: panic, failing open`',
						'Decide',
						'ein Fehler hat `allow` mit `reason: error:panic` beantwortet; bitte melden Sie ihn'
					],
					[
						'ratenbegrenzte Warnungen zum Speicher mit `suppressed` und `total`',
						'Decide',
						'Redis-Fehler oder Timeouts später Schichten, eine Zeile je Quelle und 10 s'
					],
					[
						'`dashboard stats query failed; serving demo payload`',
						'Control',
						'ClickHouse hat einen Fehler geliefert; das Dashboard zeigt Demodaten'
					],
					[
						'der Anmeldelink selbst',
						'Control (Konsolen-Emailer)',
						'ohne Resend-Schlüssel wird jede E-Mail protokolliert und ihr HTML unter `FENCEPOST_EMAIL_OUTBOX_DIR` gespeichert'
					],
					[
						'Warnungen `[fencepost] …`, höchstens stündlich',
						'das SDK',
						'kein Schlüssel, 402, abgelaufene Lizenz bei nicht erreichbarer API'
					]
				]
			},
			'**SDK-Status im Dashboard.** Die Installationsseite, das Panel zur SDK-Gesundheit in der Übersicht und das Portfolio lesen `GET /api/v1/sdk/status` → `{heartbeat, lastSeen, sdkVersion, fastPathVersion, siteKey}` (die Zeilen im Portfolio tragen `sdkHeartbeat` / `sdkLastSeen`). `heartbeat` ist `ok` (verbunden), wenn sich die Website in den letzten 10 Minuten gemeldet hat, danach `stale` und vor der ersten Meldung `never`. „Gemeldet“ ist der spätere von zwei Zeitpunkten: Jeder Aufruf, der die Lizenzprüfung von Decide besteht (`/v1/decide`, `/v1/events`, `/v1/tables`), markiert die Website als gesehen, und Decide schreibt den letzten Zeitpunkt je Website etwa einmal pro Minute an `POST /internal/v1/heartbeats`; ein Lizenzabruf (beim Start des SDK und alle 6 h) aktualisiert `last_seen_at` am Schlüssel. Ein SDK ohne jeden Traffic macht keine Decide- oder Event-Aufrufe, daher zeigt auch eine ruhige Website `stale`. Für Latenzen und Stichproben-Events nutzen Sie die Traffic-Ansicht oder `GET /api/v1/sdk/health` (ClickHouse, ohne `demo: true`). `fastPathVersion` ist die Version der kompilierten Richtlinie.'
		]
	},
	{
		heading: 'Installation prüfen',
		blocks: [
			'Gehen Sie die Verbindungen der Reihe nach von einer Shell auf einem Ihrer App-Server durch; jeder Schritt funktioniert nur, wenn der vorige geklappt hat. Ersetzen Sie den Host durch den Decide-Host, auf den Ihr SDK eingestellt ist.',
			[
				'**Decide erreichen.** `/healthz` belegt DNS, TLS und ausgehende Verbindung.',
				'**Eine Lizenz holen.** Der Status unterscheidet Schlüssel, Tarif und Control Plane.',
				'**Nach einer Entscheidung fragen**, mit dem User-Agent eines Rohwerkzeugs: Sie sollten eine bewertete Entscheidung und den `mode` der Route sehen.',
				'**Ein Event senden** und `202` bekommen.',
				'**Sehen, dass es ankommt**: in der Traffic-Ansicht des Dashboards oder über die Management-API (`GET /api/v1/sites/{id}/events`, Filter `family`, `verdict`, `route`, `from`, `to`, `limit`). Mit `EVENTS_SINK=kafka` erscheint die Zeile nach dem nächsten Bündel des Scorers; mit direktem Insert innerhalb von Sekunden.',
				'**Dann das SDK im Überwachungsmodus ausrollen** und vergleichen: Der SDK-Status auf der Installationsseite springt direkt nach dem ersten Lizenzabruf des SDK auf `ok`, und Traffic füllt sich innerhalb von Minuten. Die Testbed-App (`apps/testbed`) geht diese Schritte mit einem echten SDK in einer Beispiel-App durch: siehe [Erste Schritte → Testbed](/docs/getting-started#testbed).'
			],
			{ codeTitle: '1. Decide erreichen' },
			{ codeTitle: '2. Lizenz' },
			{ codeTitle: '3. Entscheiden' },
			{ codeTitle: '4. Events' },
			{ codeTitle: '5. Zurücklesen' },
			{
				note: 'Ein `fp_test_…`-Schlüssel ist ein echter Schlüssel einer echten Website: Alles oben schreibt in die Auswertung dieser Website. Nutzen Sie für Versuche eine Staging-Website.'
			}
		]
	},
	{
		heading: 'Fehlersuche',
		blocks: [
			{
				head: ['Symptom', 'prüfen', 'beheben'],
				rows: [
					[
						'**Das SDK tut nichts** (jede Anfrage geht durch, keine Entscheidungen, Dashboard leer)',
						'das Log Ihrer App auf eine Warnung `[fencepost]`: kein Schlüssel (`warn once and no-op`), `402` oder eine nicht erreichbare API. Dann die Schritte 1–2 aus [Installation prüfen](#verify) vom selben Host',
						'`FENCEPOST_KEY` setzen; ein 402 bedeutet, der Schlüssel ist unbekannt, abgelaufen, durch Erneuerung ersetzt oder die Website gesperrt: Legen Sie ihn unter Einstellungen → Schlüssel an oder erneuern Sie ihn; bei nicht erreichbarem Host ausgehende Verbindung/DNS reparieren, dann neu starten oder die Erneuerung nach 6 h abwarten. Auch `FENCEPOST_MODE=off` lässt das SDK verstummen'
					],
					[
						'**Das Dashboard zeigt Demodaten** (`"demo": true` in Antworten oder Zahlen, die sich nie ändern)',
						'`GET /api/v1/stats/overview` direkt an der Control Plane; das Control-Log auf `dashboard stats query failed`; ob `PUBLIC_CONTROL_URL` beim Build der SPA gesetzt war',
						'`FENCEPOST_CLICKHOUSE_URL` (oder `_EU` / `_US` für die Region der Website) einrichten und den ClickHouse-Fehler beheben. Ohne `PUBLIC_CONTROL_URL` oder mit einer Control Plane, die nicht erreichbar ist oder einen Fehler liefert, nutzt die SPA stillschweigend ihren eingebauten Mock: mit der URL neu bauen und CORS prüfen'
					],
					[
						'**Der Anmeldelink kommt nie an**',
						'`GET /auth/config` → `dev_links`; das Control-Log und `FENCEPOST_EMAIL_OUTBOX_DIR` (der Konsolen-Emailer schreibt jede Mail dorthin); `429` bei `/auth/magic-link`',
						'ohne `FENCEPOST_RESEND_API_KEY` wird nichts gesendet, und der Link steht im Log; `dev_link` in der Antwort (und der Button „Link öffnen“ im Dashboard) gibt es nur mit `FENCEPOST_ENVIRONMENT` `dev`/`test` und ohne Resend-Schlüssel. Die Grenze liegt bei 5 Links je Adresse in 15 Minuten'
					],
					[
						'**403 `{"code":"csrf"}`**',
						'den `Origin` der Anfrage gegen `FENCEPOST_CORS_ORIGINS` + `FENCEPOST_DASHBOARD_URL` + `FENCEPOST_BASE_URL`; ob `X-CSRF-Token` gesendet wurde',
						'den Origin des Dashboards genau eintragen; eine SPA auf einem anderen Origin muss das Token von `GET /auth/csrf` oder `/auth/me` holen, weil sie `fp_csrf` nicht lesen kann. Skripte: ein Management-Token statt eines Cookies verwenden'
					],
					[
						'**401 nach einem Deployment** (alle abgemeldet, oder das Token eines Skripts scheitert)',
						'ob sich `FENCEPOST_SECRET_KEY` geändert hat oder die Datenbank neu angelegt wurde (Sitzungen liegen in `user_sessions`); der Fehlertext: `Not authenticated` oder `Management token expired`',
						'ein neuer geheimer Schlüssel macht jedes Sitzungs-Cookie und jeden Link ungültig: neu anmelden. Abgelaufene Management-Tokens (standardmäßig nach 90 Tagen) brauchen ein neues Token'
					],
					[
						'**CORS-Fehler in der Browser-Konsole**',
						'den Header `Access-Control-Allow-Origin` an einer beliebigen Antwort der Control Plane; er steht selbst an 401-Antworten, fehlt er, ist der Origin nicht eingetragen',
						'den genauen Origin (Schema, Host, Port) in `FENCEPOST_CORS_ORIGINS` eintragen. Im Labor ist das Dashboard `http://localhost:8080`, nicht `127.0.0.1`'
					],
					[
						'**Cookies gelten nicht über Subdomains** (auf dem API-Host angemeldet, im Dashboard nicht)',
						'die Antwort `Set-Cookie`: in Produktion Namen mit `__Host-`, kein `Domain`, `SameSite=Lax`; das Schema der Seite',
						'Dashboard und Control Plane auf dieselbe Website legen (`app.` und `api.` einer Domain), über https; `__Host-`-Cookies werden bewusst nie über Hosts geteilt, und Browser verwerfen `Secure`-Cookies über http. Der Labormodus (`FENCEPOST_OPEN_DASHBOARD=1`) braucht gar kein Cookie'
					],
					[
						'**429 Too Many Requests**',
						'`Retry-After`; welche Grenze: Anmeldung je IP (30 in 10 min), Links je Adresse (5 in 15 min), MFA (5 in 5 min), API je Sitzung oder Token (600 pro Minute). Auf Ihrer eigenen Website ist eine Entscheidung `limit` ebenfalls ein 429 mit `Retry-After`',
						'warten oder die Einstellung `FENCEPOST_RATE_LIMIT_*` erhöhen; hinter einem Proxy `FENCEPOST_TRUSTED_PROXY_HOPS` setzen, damit sich Benutzer nicht eine IP teilen; `FENCEPOST_REDIS_URL` teilt die Zähler über Repliken'
					],
					[
						'**Events fehlen** (Entscheidungen passieren, Traffic bleibt leer)',
						'Decide-Log: `no sink configured for data region`, `clickhouse insert failed`, `buffered in memory ring`; `EVENTS_SINK=kafka` ohne laufenden Scorer (`docker compose logs scorer`); die SDK-Option `routes`; das SDK hatte keine Lizenz (ohne JWT werden Events verworfen)',
						'das Ziel für die Region der Website einrichten; den Scorer starten; bedenken Sie, dass von zehn einfachen Zulassungen eine in die Stichprobe kommt (`sample_rate` 10 gewichtet sie zurück), eine ruhige Website zeigt also wenige Zulassungszeilen'
					],
					[
						'**Verwirrung zwischen Überwachen und Durchsetzen** (im Dashboard blockiert, auf der Website trotzdem zugelassen, oder umgekehrt)',
						'`mode` und `status` der Entscheidung (Überwachen setzt 200); `GET /internal/v1/policies/{site}` für die kompilierte Version gegen `fastPathVersion` in `/api/v1/sdk/status`; ob die Richtlinie **kompiliert** und nicht nur als Entwurf gespeichert wurde',
						'der Modus der Route in der Richtlinie hat Vorrang vor der SDK-Option; rechnen Sie mit 60 s für die Aktualisierung der Richtlinie + 60 s Entscheidungs-Cache. 404 `No compiled policy` heißt, Decide nutzt seinen eingebauten Standard (Überwachen, `/blog/*` durchgesetzt)'
					],
					[
						'**Abweichende Uhren** (`401 invalid license token` direkt nach einer frischen Lizenz, oder signierte Bots werden nicht verifiziert)',
						'`date -u` auf dem App-Server, Decide und der Control Plane; `iat`/`exp` des JWT',
						'NTP überall. Decide prüft `exp` gegen seine eigene Uhr; das SDK liest es mit Ihrer; Web Bot Auth erlaubt 60 s Abweichung in die Zukunft'
					],
					[
						'**HTTP/2-Fingerprint wird nie bewertet** (kein `h2`-Beleg)',
						'ob der Header `x-h2-fingerprint` Ihre App erreicht; ob ein Client ihn setzen könnte; Node: Proxy-Merkmale schalten die eigene Erfassung ab',
						'am Proxy berechnen (nginx-ssl-fingerprint) und mit `proxy_set_header` setzen, einen Wert des Clients überschreibend; umbenennen mit `h2: { header }`. Go `net/http` sieht die Frames gar nicht'
					],
					[
						'**Redis langsam oder wackelig** (p99 steigt, späte Schichten schweigen)',
						'Logzeilen von Decide mit `suppressed`/`total`; `redis: unreachable` beim Start; `reason` der Entscheidung kommt weiter aus den Schichten 1–3',
						'Entscheidungen warten nie länger als `REDIS_HOT_PATH_TIMEOUT` (10 ms): Ein langsames Redis kostet dieses Budget und überspringt Signale zu Rate, Verhalten, JA4 und Reputation. Betreiben Sie Redis neben Decide; starten Sie Decide neu, wenn Redis wieder da ist und Decide ohne es gestartet war'
					],
					[
						'**ClickHouse im Labor wegen Speichermangel beendet** (Inserts scheitern, das Dashboard springt auf Demodaten, der Container startet neu)',
						'`docker compose ps`, `docker compose logs clickhouse`; die Speichereinstellung von Docker',
						'das Labor begrenzt ClickHouse auf 35 % der VM (`sim/clickhouse/memory.xml`) und startet es neu; geben Sie Docker mehr Speicher oder senken Sie `SIM_RPS`. Zeilen, die verloren gingen, während es weg war, werden nicht nachgespielt'
					],
					[
						'**Die Lizenz antwortet 503** (`entitlements unavailable`)',
						'Decide-Log: `internal token rejected` oder ein Verbindungsfehler; `CONTROL_URL` aus dem Netz von Decide heraus',
						'`INTERNAL_TOKEN` (Decide) gleich `FENCEPOST_INTERNAL_TOKEN` (Control) setzen; den Weg von Decide zur Control Plane reparieren. Die SDKs behalten solange ihre gecachte Lizenz'
					],
					[
						'**Ihr eigener Traffic gilt als gefälschter Bot**, oder verifizierte Bots gelten als Imitatoren',
						'welche IP das SDK gesendet hat (`ip` in `POST /v1/decide`): die Adresse des Proxys oder ein vom Client geliefertes `X-Forwarded-For`',
						'siehe [Proxys und weitergeleitete Header](#proxies): die echte Client-IP übergeben, dem Header nur hinter Ihrem eigenen Proxy vertrauen'
					]
				]
			}
		]
	},
	{
		heading: 'Management- und interne APIs',
		blocks: [
			[
				'**Management-API** (`/api/v1/*`, Sitzungs-Cookie oder `Authorization: Bearer fp_mgmt_…`, je Organisation, Admin-Rechte): Websites, Schlüssel, Richtlinien, Zulassungslisten, Nutzung, Events, Alarme und Abrechnung. Referenz: [Management-API](/docs/management-api). Die eigenen flachen Endpunkte des Dashboards (`/stats/*`, `/traffic`, `/sdk/status`, …) stehen unter [Dashboard-Statistiken](/docs/management-api#stats).',
				'**Interne API** (`/internal/v1/*`): nur für Decide. `X-Internal-Token` wird in konstanter Zeit verglichen; `GET /entitlements` nimmt den geheimen Schlüssel in `X-Fencepost-Key` (die veraltete Form `?key=` bleibt für ältere Decide-Builds erhalten und sollte nicht verwendet werden: URLs landen in Access-Logs); `GET /policies/{site_id}`; `POST /usage`; `POST /heartbeats`. Ausgenommen von CSRF und in einem vernünftigen Deployment nie aus einem Browser erreichbar.',
				'**OpenAPI** für alles, was die Control Plane anbietet, liegt unter `/docs` an der Control Plane (`http://localhost:8000/docs` im Labor).'
			]
		]
	}
];
