import type { PageText } from './text';
import {
	DECISION_ROWS,
	EVENTS_HEAD,
	MODE_ROW,
	PPC_402,
	PPC_HEAD,
	PPC_INTRO,
	ROW_CHARGED,
	ROW_IP_UA_1,
	ROW_REFERER,
	ROW_RID,
	ROW_SAMPLE,
	ROW_TS_MS,
	ppcCharged,
	proxiesIntro
} from './shared';

export const phpDe: PageText = [
	{
		heading: 'Installation',
		blocks: [
			null,
			'**Kein Laufzeitcode von Dritten.** Vorausgesetzt werden nur die PSR-Schnittstellenpakete, die PSR-15 braucht (`psr/http-message`, `psr/http-server-middleware`, `psr/http-factory`). HTTP läuft über `ext-curl` oder, wenn curl fehlt, über PHP-Streams. Das SDK wirft auf dem Pfad Ihrer Anfrage nie einen Fehler, und das Melden verzögert nie eine Antwort.'
		]
	},
	{
		heading: 'Slim und PSR-15',
		blocks: [
			null,
			'`Middleware` nimmt den Client, eine beliebige PSR-17-`ResponseFactoryInterface` und optional eine `StreamFactoryInterface`. Die Entscheidung erreicht Ihren Handler als Request-Attribut `fencepost.decision`. Mezzio- und Laminas-Pipelines nehmen sie genauso auf (`$app->pipe(...)`).',
			{
				note: 'Beginnen Sie mit `mode: "monitor"` und stellen Sie Routen im Dashboard auf Durchsetzen, sobald Sie den Entscheidungen vertrauen – ohne neues Deployment: Der Modus der Decision-API hat immer Vorrang vor `mode`. Siehe [Erste Schritte](/docs/getting-started#enforce).'
			}
		]
	},
	{
		heading: 'Laravel',
		blocks: [
			'Laravel-Middleware ist kein PSR-15, also verpacken Sie den Client in eine kleine eigene Middleware-Klasse. `decideServer()` liest dasselbe `$_SERVER`-artige Array, das Laravel und Symfony in `$request->server` halten:',
			null
		]
	},
	{
		heading: 'Symfony',
		blocks: [
			'Dasselbe Muster als Event-Subscriber auf `kernel.request` (mit so hoher Priorität, dass er vor dem Router läuft) plus `kernel.response` für die Header beim Durchlassen:',
			null,
			'Mit `symfony/psr-http-message-bridge` können Sie stattdessen direkt `Fencepost\\Middleware` verwenden.'
		]
	},
	{
		heading: 'PHP ohne Framework',
		blocks: [
			null,
			'Rufen Sie es vor jeder Ausgabe auf. `Guard::protect()` entscheidet anhand von `$_SERVER` und `$_COOKIE`, sendet eine durchgesetzte Antwort selbst und gibt `true` zurück – oder wartet einen Tarpit ab, setzt die Header zum Durchlassen mit `header()` und gibt `false` zurück.',
			'Lauffähige Beispiele für `php -S` liegen in `packages/sdk-php/examples`:',
			null
		]
	},
	{
		heading: 'Nur entscheiden',
		blocks: [
			null,
			'`decide()` wirft nie und wartet höchstens 25 ms auf die API. Es meldet einen Tarpit als `$d->plan->delay` (Sekunden) und wartet nicht.',
			{
				head: ['Eigenschaft von `Decision`', 'Bedeutung'],
				rows: [
					['`verdict`', DECISION_ROWS.verdict],
					[
						'`requestId`',
						'ULID-artige Kennung, als `rid` an die API gesendet und in `X-Fencepost-Request-Id` zurückgegeben'
					],
					['`mode`', DECISION_ROWS.mode],
					['`enforced`', 'ob `plan` eine Durchsetzung abbildet'],
					['`source`', DECISION_ROWS.source],
					['`plan`', '`Plan {kind: pass|respond, headers, status, body, delay}`'],
					['`flagged`', 'gesetzt, wenn `onError: "allow-flagged"` gegriffen hat'],
					[
						'`charged`',
						'Pay-per-Crawl (Beta): `null` außer bei Charge-Entscheidungen, `true` für ein berechnetes Zulassen'
					],
					['`score`, `family`, `verified`, `ttl`, `reason`', 'wie von der API geliefert']
				]
			}
		]
	},
	{
		heading: 'Konfiguration',
		blocks: [
			{
				head: ['Schlüssel', 'Standard', 'Beschreibung'],
				rows: [
					[
						'`key`',
						'—',
						'Geheimer Fencepost-Schlüssel. Fehlt er, warnt das SDK einmal und tut nichts.'
					],
					[
						'`apiUrl`',
						'`$FENCEPOST_API_URL` oder `https://api.fencepost.dev`',
						'Basis-URL der API.'
					],
					['`site`', '—', 'Website-Kennung, die mit Decide- und Event-Aufrufen gesendet wird.'],
					['`mode`', '`"monitor"`', MODE_ROW],
					[
						'`routes`',
						'alle',
						'Routenmuster. Anfragen, die zu keinem passen, gehen **ohne** Verarbeitung durch. Verglichen ohne Groß-/Kleinschreibung mit dem normalisierten Pfad (`/%62log/x`, `//blog//x` und `/a/../blog/x` sind `/blog/x`).'
					],
					[
						'`onError`',
						'`"allow"`',
						'Was bei Timeout oder Fehler von Decide geschieht: `"allow"` oder `"allow-flagged"`, das `X-Fencepost-Flagged: 1` setzt.'
					],
					['`tarpitMs`', '`2000`', 'Verzögerung beim Tarpit, höchstens 5000.'],
					[
						'`trustedProxies`',
						'nicht gesetzt',
						"Proxys, deren `X-Forwarded-For`-Einträgen geglaubt wird: CIDRs, Adressen, `'loopback'`, `'private'` oder eine Plattform (`'cloudflare'`, `'vercel'`, `'fly'`, `'netlify'`). Siehe [Client-IP und Proxys](#client-ip-and-proxies)."
					],
					[
						'`trustProxy`',
						'`false`',
						"Veraltete Kurzform für `'trustedProxies' => ['loopback', 'private']` (von rechts gelesen; nicht mehr der linke Eintrag); wird ignoriert, wenn `trustedProxies` gesetzt ist."
					],
					[
						'`maxCacheEntries`',
						'`10000`',
						'Obergrenze des LRU-Caches für Entscheidungen im Prozess (je `ip`, `ua`, Methode und normalisiertem Pfad).'
					],
					['`readyTimeoutMs`', '`500`', 'Budget für den ersten Lizenzabruf im Request.'],
					[
						'`flushIntervalMs`',
						'`5000`',
						'Intervall für gebündelte Events bei `flush()` in langlebigen Workern.'
					],
					['`licenseRefreshMs`', '`21600000`', 'Intervall für das Erneuern der Lizenz (6 h).'],
					[
						'`store`',
						'`"auto"`',
						'Wo die Lizenz zwischen Anfragen liegt: `"auto"` (APCu, wenn aktiviert, sonst eine Datei), `"apcu"`, `"file"`, `"memory"` oder ein `Fencepost\\Store\\Store`.'
					],
					['`cacheDir`', '`sys_get_temp_dir()/fencepost`', 'Verzeichnis des Datei-Speichers.'],
					[
						'`transport`',
						'`CurlTransport`, sonst `StreamTransport`',
						'Ein `Fencepost\\Transport`.'
					],
					[
						'`logger`',
						'`error_log()`',
						'Ein Callable mit einem String oder ein Objekt mit `warning()` (jeder PSR-3-Logger).'
					],
					[
						'`autoFlush`',
						'`true`',
						'Am Ende der Anfrage Events senden und eine fällige Lizenzerneuerung ausführen.'
					],
					[
						'`finishRequest`',
						'`true`',
						'Zuerst `fastcgi_finish_request()` (oder `litespeed_finish_request()`) aufrufen, damit diese Arbeit erst geschieht, wenn der Client seine Antwort hat.'
					]
				]
			}
		]
	},
	{
		heading: 'Vorrang des Modus und der Notschalter',
		blocks: [
			'Maßgeblich ist der Modus je Route im Dashboard: Eine Entscheidung der API trägt den Modus der passenden Routenregel (oder den Standard der Website), und das SDK folgt ihm – so stellen Sie eine Route im Dashboard ohne neues Deployment von Überwachen auf Durchsetzen. `mode` ist nur der Standard für Entscheidungen ohne Modus: Fast-Path- und fail-open-Entscheidungen. Das ist dieselbe Regel wie im Node-, Python-, Go- und Ruby-SDK.',
			{
				note: "Notschalter: `mode: \"off\"` nimmt Fencepost ganz aus dem Pfad. Die Middleware ruft Ihren Handler direkt auf, `Guard::protect()` gibt sofort `false` zurück, keine Lizenz wird geholt, und es gibt keine Decide-Aufrufe, keine Events und keine Header. Verbinden Sie ihn mit einer Umgebungsvariablen (`'mode' => getenv('FENCEPOST_MODE') ?: 'monitor'`) und setzen Sie im Notfall `FENCEPOST_MODE=off`."
			}
		]
	},
	{
		heading: 'Client-IP und Proxys',
		blocks: [
			proxiesIntro('trustedProxies', '`REMOTE_ADDR`'),
			null,
			{
				note: 'Nicht gesetzt (der Standard): nur die Socket-Gegenstelle, kein Header wird gelesen. **Geändert:** Das veraltete `trustProxy => true` bedeutet jetzt `loopback` + `private`, von rechts gelesen; bisher nahm es den linken Eintrag von `X-Forwarded-For`, den jeder Client setzen kann. Plattform-Header zählen nur aus den veröffentlichten Bereichen der Plattform, über einen vertrauten Proxy oder ohne Socket-Adresse. Das SDK schreibt je `Client` eine Warnung, wenn eine Anfrage `X-Forwarded-For` mitbringt und `trustedProxies` nicht gesetzt ist. `[]` vertraut niemandem.'
			}
		]
	},
	{ heading: 'Routenmuster', blocks: [null] },
	{
		heading: 'Der Lebenszyklus einer PHP-Anfrage',
		blocks: [
			'Die anderen SDKs laufen in einem langlebigen Prozess mit Hintergrund-Threads oder Goroutinen. Klassisches PHP (PHP-FPM, mod_php) beginnt jede Anfrage von vorn und hat keinen Hintergrund-Thread, daher teilt dieses SDK die Arbeit danach auf, wann sie laufen kann:',
			{
				head: ['Arbeit', 'Go / Ruby / Node', 'PHP'],
				rows: [
					[
						'Lizenzabruf beim ersten Einsatz',
						'im Hintergrund, Anfragen warten ≤ 500 ms',
						'nur bei der ersten Anfrage im Request, begrenzt durch `readyTimeoutMs`; schlägt er fehl, geht die Anfrage durch, und der Abruf wird am Ende dieser Anfrage mit dem vollen Budget von 10 s wiederholt; andere Anfragen warten 1 min, dann 2 und 4, höchstens 5 min (±20 %)'
					],
					[
						'Lizenz erneuern (6 h)',
						'Ticker im Hintergrund',
						'nie im Request: am Ende einer Anfrage (nach `fastcgi_finish_request()`), immer nur ein Worker (Sperre im Speicher); eine fehlgeschlagene Erneuerung wird nach 5 min wiederholt'
					],
					[
						'Speicherort der Lizenz',
						'Arbeitsspeicher',
						'APCu (vom Pool geteilt) oder eine JSON-Datei mit `0600` in `cacheDir`, damit der Pool einmal abruft statt bei jeder Anfrage. Die Datei enthält das Lizenz-JWT, die Tabellen und die Richtlinie, nie den geheimen Schlüssel'
					],
					[
						'Events bündeln',
						'im Hintergrund, alle 5 s oder ab 50',
						'während der Anfrage gepuffert und an ihrem Ende gesendet, nachdem die Antwort raus ist (Bündel von ≤ 50, Timeout 2 s); langlebige Worker rufen `flush()` auf (siehe unten)'
					],
					[
						'Stichprobe: jedes zehnte Zulassen',
						'Zähler im Prozess (1., 11., …)',
						'vom Pool geteilter APCu-Zähler, wenn verfügbar; sonst wird jedes Zulassen mit Wahrscheinlichkeit 1/10 behalten, was die mit `sample_rate` gewichteten Summen unverzerrt lässt'
					],
					[
						'Entscheidungs-Cache',
						'LRU im Prozess',
						'LRU im Prozess, zusätzlich in APCu geschrieben, wenn verfügbar (ein FPM-Prozess vergisst seinen LRU nach jeder Anfrage)'
					],
					[
						'Keep-alive ohne Traffic (eine Website ohne Anfragen soll nicht als veraltet gelten)',
						'im Hintergrund, alle 5 min, wenn sonst nichts Decide erreicht hat',
						'kein Timer: Rufen Sie `$fp->keepAlive()` per Cronjob oder Scheduler auf, siehe unten'
					],
					[
						'Verbindung zu Decide',
						'bleibt offen',
						'unter FPM je Anfrage eine neue Verbindung (PHP 8.5+ verwendet sie über ein persistentes curl-Share-Handle anfragenübergreifend wieder); in einem langlebigen Worker bleibt sie offen'
					]
				]
			},
			'Kurz gesagt: Die Lizenz wird **einmal im Request** geholt, bei der ersten Anfrage, und dann über APCu oder eine Datei mit `0600` geteilt; das Erneuern alle 6 Stunden und das Senden der Events geschehen **nach der Antwort**, über `fastcgi_finish_request()`. Die Arbeit am Ende der Anfrage läuft in einer Shutdown-Funktion, die sich als letzte registriert, sodass Ihre eigenen Shutdown-Funktionen noch vor `fastcgi_finish_request()` laufen. Unter PHP-FPM sieht der Client seine Antwort vor jedem Netzwerkaufruf von Fencepost; unter `php -S` und anderen SAPIs ohne `fastcgi_finish_request()` wird gesendet, bevor die Verbindung schließt.',
			"**Langlebige Worker** (RoadRunner, FrankenPHP im Worker-Modus, Swoole, ReactPHP): Behalten Sie einen `Client` für die ganze Lebensdauer des Workers und rufen Sie nach jeder Antwort `$fp->flush()` auf. Es sendet nur, wenn 50 Events warten oder 5 s vergangen sind (die Regel des Go-SDK), kostet also bei den meisten Anfragen nichts. `$fp->close()` sendet alles. Übergeben Sie `'store' => 'memory'`, wenn Sie weder APCu noch eine Datei wollen.",
			{
				note: '**Das Budget von 25 ms** umfasst DNS, Verbindungsaufbau und TLS. Öffnet jede FPM-Anfrage eine neue Verbindung zu einer weit entfernten API, kann schon der Handshake es überschreiten, und das SDK lässt durch (`source: error`). Nutzen Sie PHP 8.5+ (persistentes curl-Share), einen langlebigen Worker oder einen API-Endpunkt nahe an Ihren Servern.'
			}
		]
	},
	{
		heading: 'Events und Datenschutz',
		blocks: [
			'Jede an `/v1/events` gesendete Zeile enthält genau diese Felder, wie beim Go-SDK:',
			{
				head: EVENTS_HEAD,
				rows: [
					ROW_RID,
					ROW_TS_MS,
					['`site`', 'die Option `site`, falls gesetzt'],
					ROW_IP_UA_1,
					['`path`, `method`', 'Pfad der Anfrage (ohne Query) und Methode'],
					[
						'`verdict`, `source`, `mode`, `family`, `verified`, `score`, `flagged`',
						'aus der Entscheidung'
					],
					ROW_CHARGED,
					ROW_REFERER,
					ROW_SAMPLE
				]
			},
			{
				note: '**Referer: nur der Host, nur von anderen Websites.** `referer_host` ist der Hostname des `Referer` (kleingeschrieben, ohne Port und führendes `www.`) und wird nur gesetzt, wenn er sich vom Host der Anfrage unterscheidet (`X-Forwarded-Host`, sonst `Host`). Pfad, Query, Schema und Zugangsdaten werden nie behalten.'
			},
			'Von zehn einfachen Zulassungen kommt eine in die Stichprobe; jedes Nicht-Zulassen, jedes markierte und jedes berechnete Zulassen wird gesendet. Der Puffer ist begrenzt (1000). Die Decision-API kürzt `ip` auf das /24- bzw. /48-Präfix und ersetzt `ua` durch einen 64-Bit-Hash, bevor etwas in die Auswertung gelangt. Details unter [Datenschutz & Daten](/docs/privacy#event-rows).'
		]
	},
	{
		heading: 'Pay-per-Crawl (Beta)',
		blocks: [
			PPC_INTRO,
			{ head: PPC_HEAD, rows: [PPC_402, ppcCharged('die Antwort')] },
			{
				note: 'Die `headers`-Map kommt aus dem Netz, daher werden nur unbedenkliche Einträge übernommen: Namen, die `Fencepost\\PayCrawl::DECIDE_HEADER_NAME_PATTERN` entsprechen, `^crawler-[a-z0-9-]{1,48}$` (ohne Groß-/Kleinschreibung), Werte aus höchstens 256 druckbaren ASCII-Zeichen (kein CR, LF oder NUL), höchstens 8 Einträge. Alles andere, etwa `Set-Cookie`, `Location` oder `Content-Type`, fällt weg. Der `body` von Decide wird verwendet, wenn er höchstens 2048 Bytes ohne NUL hat, mit angehängter Request-ID; sonst trägt die 402 den Standardtext `Access denied.`. Eine Charge-Entscheidung wird nie gecacht.'
			}
		]
	},
	{
		heading: 'Fail-open-Garantien',
		blocks: [
			[
				'`decide()`, `decideServer()`, die Middleware, `Guard::protect()`, `flush()` und die Arbeit beim Shutdown fangen jedes `Throwable` ab. Jeder interne Fehler wird zu einem Zulassen, und die Anfrage geht weiter. Ausnahmen aus **Ihrem** Handler werden nicht verschluckt.',
				'Das Melden von Events verzögert nie eine Antwort. Ein langsamer oder toter Event-Endpunkt kostet nach dem Senden der Antwort höchstens 2 s Worker-Zeit.',
				'Lizenzprobleme (402, Ablauf, nicht erreichbare API, ein nicht beschreibbarer Speicher) machen das SDK zu einem wirkungslosen Durchreicher mit stündlicher Warnung. Ihre Website bleibt erreichbar, nur ungefiltert.',
				'Anfragen außerhalb von `routes` gehen ohne jede Verarbeitung durch. `close()` ist idempotent; ein geschlossener Client lässt alles durch.'
			]
		]
	}
];
