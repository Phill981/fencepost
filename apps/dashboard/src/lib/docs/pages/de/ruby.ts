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

export const rubyDe: PageText = [
	{
		heading: 'Installation',
		blocks: [
			null,
			'**Keine Abhängigkeiten:** nur die Standardbibliothek (`net/http`, `ipaddr`, `json`). Das Gem hängt nicht einmal von `rack` ab. Das SDK wirft auf dem Pfad Ihrer Anfrage nie einen Fehler, und das Melden hält nie eine Anfrage auf.'
		]
	},
	{
		heading: 'Middleware einbinden',
		blocks: [
			null,
			'Hinter einem Load Balancer oder CDN, das `X-Forwarded-For` setzt, ergänzen Sie `trusted_proxies:` (siehe [Client-IP und Proxys](/docs/ruby#client-ip-and-proxies)). Rails’ eigenes `ActionDispatch::RemoteIp` ändert `REMOTE_ADDR` nicht, daher sieht das SDK sein Ergebnis nicht.',
			null,
			null,
			null,
			'Eine lauffähige App liegt in `packages/sdk-ruby/examples/config.ru`:',
			null,
			'**Ein Client, mehrere Stacks:** `Fencepost::Middleware.new(app, client: fp)` teilt sich einen `Fencepost::Client` (eine Lizenz, ein Entscheidungs-Cache, eine Event-Warteschlange). Jedes andere Schlüsselwort ist eine Client-Option.',
			{
				note: 'Beginnen Sie mit `mode: "monitor"` und stellen Sie Routen im Dashboard auf Durchsetzen, sobald Sie den Entscheidungen vertrauen – ohne neues Deployment: Der Modus der Decision-API hat immer Vorrang vor `mode`. Siehe [Erste Schritte](/docs/getting-started#enforce).'
			}
		]
	},
	{
		heading: 'Nur entscheiden',
		blocks: [
			'Will Ihr Framework die Entscheidung, aber nicht das Durchsetzen, rufen Sie `decide` und `apply` selbst auf. `decide` meldet einen Tarpit als `d.plan.delay` (Sekunden) und wartet nicht; das Warten übernimmt `apply`. Die Middleware ist `decide` gefolgt von `apply` und legt die Entscheidung außerdem in `env["fencepost.decision"]` für Ihre App ab.',
			null,
			{
				head: ['Feld von `Decision`', 'Bedeutung'],
				rows: [
					['`verdict`', DECISION_ROWS.verdict],
					[
						'`request_id`',
						'ULID-artige Kennung, als `rid` an die API gesendet und in `X-Fencepost-Request-Id` zurückgegeben'
					],
					['`mode`', DECISION_ROWS.mode],
					['`enforced`', 'ob `plan` eine Durchsetzung abbildet'],
					['`source`', DECISION_ROWS.source],
					['`plan`', '`Plan(kind: "pass"|"respond", headers, status, body, delay)`'],
					['`flagged`', 'gesetzt, wenn `on_error: "allow-flagged"` gegriffen hat'],
					[
						'`charged`',
						'Pay-per-Crawl (Beta): `nil` außer bei Charge-Entscheidungen, `true` für ein berechnetes Zulassen'
					],
					['`score`, `family`, `verified`, `ttl`, `reason`', 'wie von der API geliefert']
				]
			},
			'Namen von Antwort-Headern werden kleingeschrieben (Rack 3 verlangt das, Rack 2 akzeptiert es; HTTP-Header-Namen unterscheiden nicht zwischen Groß- und Kleinschreibung).'
		]
	},
	{
		heading: 'Konfiguration',
		blocks: [
			{
				head: ['Option', 'Standard', 'Beschreibung'],
				rows: [
					[
						'`key`',
						'—',
						'Geheimer Fencepost-Schlüssel. Fehlt er, warnt das SDK einmal und tut nichts.'
					],
					[
						'`api_url`',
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
						'`on_error`',
						'`"allow"`',
						'Was bei Timeout oder Fehler von Decide geschieht: `"allow"` oder `"allow-flagged"`, das `X-Fencepost-Flagged: 1` setzt.'
					],
					['`tarpit_delay`', '`2`', 'Verzögerung beim Tarpit in Sekunden, höchstens 5.'],
					[
						'`trusted_proxies`',
						'`nil`',
						'Proxys, deren `X-Forwarded-For`-Einträgen geglaubt wird: CIDRs, Adressen, `"loopback"`, `"private"` oder eine Plattform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). Siehe [Client-IP und Proxys](#client-ip-and-proxies).'
					],
					[
						'`trust_proxy`',
						'`false`',
						'Veraltete Kurzform für `trusted_proxies: %w[loopback private]` (von rechts gelesen; nicht mehr der linke Eintrag); wird ignoriert, wenn `trusted_proxies` gesetzt ist.'
					],
					[
						'`max_cache_entries`',
						'`10000`',
						'Obergrenze des LRU-Caches für Entscheidungen (je `ip`, `ua`, Methode und normalisiertem Pfad).'
					],
					[
						'`ready_timeout`',
						'`0.5`',
						'Wie viele Sekunden die ersten Anfragen auf die Start-Lizenz warten.'
					],
					[
						'`flush_interval`',
						'`5`',
						'Intervall in Sekunden, in dem gebündelte Events gesendet werden.'
					],
					[
						'`license_refresh`',
						'`21600`',
						'Intervall in Sekunden für das Erneuern der Lizenz (6 h).'
					],
					[
						'`license_retry`',
						'`5`',
						'Erste Wartezeit (Sekunden) bis zum erneuten Versuch, solange noch keine Lizenz vorliegt; sie verdoppelt sich je Versuch, höchstens 5 min, ±20 %.'
					],
					[
						'`keep_alive`',
						'`nil`',
						'Keep-alive ohne Traffic (README „Keep-alive (idle sites)“): `nil` = an, außer in einer Serverless-Funktion; `true` schaltet es fest ein, `false` aus.'
					],
					['`keep_alive_interval`', '`300`', 'Sekunden zwischen zwei Keep-alives.'],
					[
						'`logger`',
						'`Kernel#warn`',
						'Ein `Logger` (bekommt `#warn`) oder ein beliebiges Callable mit einem String.'
					]
				]
			}
		]
	},
	{
		heading: 'Vorrang des Modus und der Notschalter',
		blocks: [
			'Maßgeblich ist der Modus je Route im Dashboard: Eine Entscheidung der API trägt den Modus der passenden Routenregel (oder den Standard der Website), und das SDK folgt ihm – so stellen Sie eine Route im Dashboard ohne neues Deployment von Überwachen auf Durchsetzen. `mode` ist nur der Standard für Entscheidungen ohne Modus: Fast-Path- und fail-open-Entscheidungen. Das ist dieselbe Regel wie im Node-, Python- und Go-SDK.',
			{
				note: 'Notschalter: `mode: "off"` nimmt Fencepost ganz aus dem Pfad. Die Middleware ruft Ihre App direkt auf, kein Lizenz-Thread startet, und es gibt keine Decide-Aufrufe, keine Events und keine Header. Verbinden Sie ihn mit einer Umgebungsvariablen (`mode: ENV.fetch("FENCEPOST_MODE", "monitor")`), setzen Sie dann `FENCEPOST_MODE=off` und starten Sie neu.'
			}
		]
	},
	{
		heading: 'Threads und forkende Server',
		blocks: [
			'`Fencepost::Client` ist threadsicher (Puma, Falcon-Threads, Sidekiq). Seine zwei Hintergrund-Threads (Lizenz erneuern, Events senden) starten verzögert bei der ersten Anfrage **in jedem Prozess**: Der Client merkt sich die PID, daher braucht ein vorladender Server (Puma-Cluster mit `preload_app!`, Unicorn, Passenger) keinen `on_worker_boot`-Hook.',
			'Rufen Sie `fp.start` selbst auf, um die Lizenz schon beim Start zu holen. Noch wartende Events werden `at_exit` gesendet (höchstens 2 s Wartezeit); `fp.close` tut dasselbe ausdrücklich.'
		]
	},
	{
		heading: 'Client-IP und Proxys',
		blocks: [
			proxiesIntro('trusted_proxies', '`REMOTE_ADDR`'),
			null,
			{
				note: 'Nicht gesetzt (`nil`, der Standard): nur die Socket-Gegenstelle, kein Header wird gelesen. **Geändert:** Das veraltete `trust_proxy: true` bedeutet jetzt `loopback` + `private`, von rechts gelesen; bisher nahm es den linken Eintrag von `X-Forwarded-For`, den jeder Client setzen kann. Plattform-Header zählen nur aus den veröffentlichten Bereichen der Plattform, über einen vertrauten Proxy oder ohne Socket-Adresse. Das SDK schreibt eine Warnung, wenn eine Anfrage `X-Forwarded-For` mitbringt und `trusted_proxies` nil ist. `[]` vertraut niemandem.'
			}
		]
	},
	{ heading: 'Routenmuster', blocks: [null] },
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
			'Von zehn einfachen Zulassungen wird eine behalten; jedes Nicht-Zulassen, jedes markierte und jedes berechnete Zulassen wird gesendet. Die Warteschlange ist begrenzt (1000): Ist sie voll, werden Events verworfen, statt eine Anfrage aufzuhalten. Die Decision-API kürzt `ip` auf das /24- bzw. /48-Präfix und ersetzt `ua` durch einen 64-Bit-Hash, bevor etwas in die Auswertung gelangt. Details unter [Datenschutz & Daten](/docs/privacy#event-rows).'
		]
	},
	{
		heading: 'Pay-per-Crawl (Beta)',
		blocks: [
			PPC_INTRO,
			{ head: PPC_HEAD, rows: [PPC_402, ppcCharged('die Antwort')] },
			{
				note: 'Die `headers`-Map kommt aus dem Netz, daher werden nur unbedenkliche Einträge übernommen: Namen, die `Fencepost::PayCrawl::DECIDE_HEADER_NAME_PATTERN` entsprechen, `^crawler-[a-z0-9-]{1,48}$` (ohne Groß-/Kleinschreibung), Werte aus höchstens 256 druckbaren ASCII-Zeichen (kein CR, LF oder NUL), höchstens 8 Einträge. Alles andere, etwa `Set-Cookie`, `Location` oder `Content-Type`, fällt weg. Der `body` von Decide wird verwendet, wenn er höchstens 2048 Bytes ohne NUL hat, mit angehängter Request-ID; sonst trägt die 402 den Standardtext `Access denied.`. Eine Charge-Entscheidung wird nie gecacht.'
			}
		]
	},
	{
		heading: 'Fail-open-Garantien',
		blocks: [
			[
				'`decide`, `apply` und der SDK-Teil der Middleware fangen alles ab außer der Prozesssteuerung (`SignalException`, `SystemExit`, `NoMemoryError` und ein äußeres `Timeout.timeout`, das auslöst). Jeder interne Fehler wird zu einem Zulassen, und die Anfrage geht weiter. Ausnahmen aus **Ihrer** App werden nicht verschluckt.',
				'Hintergrund-Threads fangen ebenfalls ab und können den Prozess nie zum Absturz bringen.',
				'Das Melden von Events läuft nebenher. Ein langsamer oder toter Event-Endpunkt bremst nie eine Anfrage.',
				'Lizenzprobleme (402, Ablauf, nicht erreichbare API) machen das SDK zu einem wirkungslosen Durchreicher mit stündlicher Warnung. Ihre Website bleibt erreichbar, nur ungefiltert.',
				'Anfragen außerhalb von `routes` gehen ohne jede Verarbeitung durch. `close` ist idempotent; ein geschlossener Client lässt alles durch.'
			]
		]
	}
];
