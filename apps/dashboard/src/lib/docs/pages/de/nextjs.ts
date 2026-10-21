import type { PageText } from './text';

export const nextjsDe: PageText = [
	{ heading: 'Installation', blocks: [null] },
	{
		heading: 'Middleware einbinden',
		blocks: [
			null,
			'`next` brauchen Sie nur als Abhängigkeit Ihrer eigenen App – der Wrapper ist gegen eine minimale strukturelle Schnittstelle typisiert, und das Paket kompiliert ohne sie.',
			{
				note: 'Halten Sie `FENCEPOST_KEY` auf dem Server. Rollen Sie mit `mode: "monitor"` aus und stellen Sie Routen im Dashboard auf Durchsetzen, sobald Sie den Entscheidungen vertrauen – ohne neues Deployment, siehe [Erste Schritte](/docs/getting-started#enforce).'
			}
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
						'`apiUrl`',
						'`$FENCEPOST_API_URL` oder `https://api.fencepost.dev`',
						'Basis-URL der API.'
					],
					['`site`', '—', 'Website-Kennung, die mit Decide- und Event-Aufrufen gesendet wird.'],
					[
						'`mode`',
						'`"monitor"`',
						'`"monitor"` (nur protokollieren, nie eingreifen) oder `"enforce"` (Entscheidungen umsetzen) ist der Standard für Entscheidungen ohne eigenen Modus (Fast Path, fail-open): Sobald die Decision-API einen Modus liefert – den der Routenregel aus dem Dashboard –, folgt das SDK ihm. `"off"` ist der Notschalter: Das SDK tut nichts, ohne API-Aufrufe, Events oder Header. Jeder andere Wert bedeutet `"monitor"`.'
					],
					[
						'`routes`',
						'alle',
						'Routenmuster; nicht passende Anfragen werden **ohne** jede Verarbeitung durchgelassen. Verglichen ohne Groß-/Kleinschreibung mit dem normalisierten Pfad (`/%62log/x`, `//blog//x` und `/a/../blog/x` sind `/blog/x`).'
					],
					[
						'`onError`',
						'`"allow"`',
						'Bei Timeout oder Fehler von Decide: `"allow"` oder `"allow-flagged"` (setzt `X-Fencepost-Flagged: 1`).'
					],
					[
						'`cachePath`',
						'—',
						'Optionaler Dateipfad, unter dem der Lizenz- und Tabellen-Cache gespeichert wird (nur für den Eigentümer lesbar, `0600`, über eine temporäre Datei und Umbenennen: er enthält das Lizenz-JWT).'
					],
					['`tarpitMs`', '`2000`', 'Verzögerung beim Tarpit, höchstens 5000 ms.'],
					[
						'`maxCacheEntries`',
						'`10000`',
						'Obergrenze des LRU-Caches für Entscheidungen (je `ip`, `ua`, Methode und normalisiertem Pfad).'
					],
					[
						'`exposeTrafficClass`',
						'`false`',
						'Bot-freie Analytics: setzt bei durchgelassenen Anfragen ein grobes Kennzeichen `human` / `automated` (`decision.trafficClass`, Header `x-fencepost-traffic`). Siehe [Bot-freie Analytics](#bot-free-analytics-opt-in).'
					],
					[
						'`trustedProxies`',
						'nicht gesetzt (nur die Socket-Adresse; Next.js: Vercel/Netlify erkannt)',
						'Proxys, deren `x-forwarded-for`-Einträgen geglaubt wird: CIDRs, Adressen, `"loopback"`, `"private"` oder eine Plattform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). Siehe [Client-IP und Proxys](#client-ip-and-proxies).'
					],
					[
						'`keepAlive`',
						'automatisch',
						'Keep-alive ohne Traffic (README „Keep-alive (idle sites)“): an in einem langlebigen Node.js-Prozess, aus in Edge-Runtimes, Cloudflare Workers und Serverless-Funktionen. `true` schaltet es fest ein, `false` aus.'
					],
					[
						'`onDecision`',
						'—',
						'`(decision, context) => void`, aufgerufen nach jeder Entscheidung (auch übergangene, wirkungslose und die des Notschalters) mit den Fakten der Anfrage, aus denen sie entstand. Siehe [Status und Entscheidungs-Hook](#status-and-the-decision-hook).'
					]
				]
			},
			'Maßgeblich ist der Modus je Route im Dashboard: Sobald eine Entscheidung der API einen Modus trägt (den der passenden Routenregel oder den Standard der Website), folgt ihm das SDK; `mode` gilt nur für Entscheidungen ohne Modus – Fast-Path-Entscheidungen, gecachte Entscheidungen ohne Modus und fail-open-Entscheidungen.',
			{
				note: 'Notschalter: `mode: "off"` nimmt Fencepost ganz aus dem Pfad – kein Lizenzabruf, keine Decide-Aufrufe, keine Events, keine Header. Verbinden Sie ihn mit einer Umgebungsvariablen (`mode: process.env.FENCEPOST_MODE === "off" ? "off" : "monitor"`), setzen Sie dann `FENCEPOST_MODE=off` und rollen Sie neu aus oder starten Sie neu.'
			},
			'Die ganze Intelligenz – Tabellen, Gewichte, Richtlinie – kommt vom Server, gebunden an ein Lizenz-JWT. Das SDK enthält keine eigene Erkennungslogik.'
		]
	},
	{
		heading: 'Client-IP und Proxys',
		blocks: [
			'`trustedProxies` nennt die Proxys, deren `X-Forwarded-For`-Einträgen geglaubt wird: CIDRs oder Adressen, `loopback`, `private` oder eine Plattform, deren Client-IP-Header verbindlich ist (`cloudflare` → `CF-Connecting-IP`, `vercel` → `X-Vercel-Forwarded-For`, `fly` → `Fly-Client-IP`, `netlify` → `X-Nf-Client-Connection-Ip`). Liegt die Gegenstelle (die an `handle` übergebene `ip`) außerhalb der vertrauten Bereiche, ist sie der Client; sonst wird `X-Forwarded-For` von rechts gelesen, und die erste nicht vertraute Adresse gilt. Plattform-Header zählen nur aus den veröffentlichten Bereichen der Plattform, über einen vertrauten Proxy oder ohne Socket-Adresse. Genaue Regeln, Voreinstellungen und die gemeinsamen Testvektoren: [Proxys und weitergeleitete Header](/docs/connectivity#proxies).',
			null,
			{
				note: '**Geänderter Standard.** Nicht gesetzt ist die Client-IP nur die Socket-Adresse (die übergebene `ip`), kein Header wird gelesen; das SDK warnt einmal je Instanz, wenn eine Anfrage `x-forwarded-for` mitbringt. Die Next.js-Middleware kennt keine Socket-Adresse, daher wählt `fencepost()` aus `@fencepost/node/next` die Plattform-Voreinstellung auf Vercel (`VERCEL=1`) und Netlify (`NETLIFY=true` oder dessen Edge-Laufzeit) selbst und warnt sonst einmal und sendet **keine Client-IP**, bis Sie `trustedProxies` setzen (etwa `["loopback"]` hinter einem Reverse Proxy auf demselben Host). Bisher galt der linke Eintrag von `x-forwarded-for`, den jeder Client setzen kann. Mit `trustedProxies` und ohne Socket beginnt die Suche beim rechten Eintrag; `[]` vertraut niemandem.'
			}
		]
	},
	{
		heading: 'Routenmuster',
		blocks: [null, 'Anfragen außerhalb von `routes` werden ohne jede Verarbeitung durchgelassen.']
	},
	{
		heading: 'Kern-API (jeder Node-Server)',
		blocks: [
			'Außerhalb von Next.js legen Sie eine Instanz an und rufen `handle()` aus Ihrem eigenen Request-Handler auf.',
			null
		]
	},
	{
		heading: 'Aufbau einer Entscheidung',
		blocks: [
			'`handle()` liefert (und scheitert nie) mit:',
			{
				head: ['Feld', 'Bedeutung'],
				rows: [
					['`verdict`', '`allow` | `limit` | `cache` | `tarpit` | `block`'],
					[
						'`requestId`',
						'ULID-artige Kennung, auch an die API gesendet und in `X-Fencepost-Request-Id` zurückgegeben'
					],
					[
						'`mode`',
						'wirksamer Modus: der der Decision-API, sonst der konfigurierte (`monitor` setzt nie durch; `off`, wenn ausgeschaltet)'
					],
					['`enforced`', 'ob `plan` eine Durchsetzung abbildet'],
					['`source`', '`fastpath` | `cache` | `api` | `error` | `noop` | `bypass` | `off`'],
					['`plan`', '`{ kind: "pass" | "respond", headers, status?, body?, delayMs? }`'],
					['`flagged`', 'gesetzt, wenn `onError: "allow-flagged"` gegriffen hat'],
					[
						'`charged`',
						'Pay-per-Crawl (Beta): nur bei Charge-Entscheidungen gesetzt, `true` für ein berechnetes Zulassen'
					]
				]
			}
		]
	},
	{
		heading: 'Status und Entscheidungs-Hook',
		blocks: [
			'`fp.status()` (auch an der Next.js-Middleware-Funktion) liefert eine Momentaufnahme dessen, was das SDK weiß – für eine Statusseite oder eine Logzeile – und wirft nie: `license.state` (`off`, `no-key`, `loading`, `ok`, `payment-required`, `rejected`, `unreachable`, `expired`) mit den unbedenklichen JWT-Claims und dem letzten Fehler, `tablesVersion`, `policySnapshot`, die `decide`-Zähler (`calls`, `errors`, `timeouts`, `lastLatencyMs`, `lastError`), die `events`-Zähler (`queued`, `recorded`, `sent`, `batches`, `failed`, `dropped`), `decisions` nach Quelle und `lastError`.',
			'`onDecision(decision, context)` läuft nach jedem `handle()`, auch bei übergangenen Routen, wirkungslosen Aufrufen ohne Schlüssel und dem Notschalter, mit `context` = `{ path, method, ip, ua, latencyMs, decideLatencyMs? }`. Auf ihn wird nicht gewartet, und was er wirft, wird verschluckt. Das [Install-Testbed](/docs/getting-started#testbed) baut auf diesen beiden auf.'
		]
	},
	{
		heading: 'Was das SDK tut',
		blocks: [
			[
				'**Erfassen** – IP (siehe [Client-IP und Proxys](#client-ip-and-proxies)), UA, ausgewählte Header in fester Reihenfolge (`accept`, `accept-language`, `accept-encoding`, `referer`, `sec-fetch-*`, die Web-Bot-Auth-Header `signature*` und die Pay-per-Crawl-Header `crawler-max-price` / `crawler-exact-price`), Pfad, Methode und, falls vorhanden, das Fencepost-Token (Header `X-Fencepost-Token` oder Cookie `_fencepost`).',
				'**Fast Path** – UA und IP werden gegen die gecachten Tabellen der Betreiber und Suchmaschinen geprüft. Ein sicherer Treffer (UA-Token **und** IP in den veröffentlichten Bereichen der Familie, oder ein UA eines Rohwerkzeugs wie `python-requests`/`curl`/`Go-http-client`/`Scrapy`) liefert ohne Netzwerkaufruf eine lokale Entscheidung. Im Zweifel geht es weiter zur API.',
				'**Entscheiden** – `POST /v1/decide` mit einem **harten Timeout von 25 ms**. Entscheidungen werden je `ip`, `ua`, Methode und normalisiertem Pfad für `ttl` Sekunden in einem begrenzten LRU-Cache (höchstens 10.000 Einträge) gehalten; ein `ttl` von 0 und jede Pay-per-Crawl-Entscheidung werden nie gecacht. Bei Timeout oder Fehler gilt das konfigurierte `onError`.',
				'**Durchsetzen** – `allow`: durchlassen · `limit`: 429 + `Retry-After` · `cache`: durchlassen mit `X-Fencepost-Cache-Hint` · `tarpit`: bis zu 5 s verzögern, dann durchlassen · `block`: 403 (oder der Status aus der Richtlinie) mit einem kurzen Text samt Request-ID. Ist der wirksame Modus `monitor`, setzt das SDK nie durch.',
				'**Melden** – stichprobenartige, asynchrone Events an `POST /v1/events`, alle 5 s oder ab 50 Events gesendet. Bei einfachem Zulassen jede zehnte Anfrage; jedes Nicht-Zulassen und jedes markierte Zulassen wird gemeldet. Siehe [Events und Datenschutz](#events-and-privacy).',
				'**Lizenz erneuern** – beim Start und alle 6 h liefert `GET /v1/license` ein JWT und die Tabellenversion. Ein 402 macht das SDK wirkungslos (stündlich eine Warnung). Ist die API nicht erreichbar, arbeiten das gecachte JWT und die Tabellen bis zum Ablauf des JWT (24 h) weiter; danach tut das SDK nichts mehr. Solange noch gar keine Lizenz geholt wurde, wird der Abruf alle 30 s wiederholt.'
			]
		]
	},
	{
		heading: 'Events und Datenschutz',
		blocks: [
			'Jede Event-Zeile enthält genau diese Felder:',
			{
				head: ['Feld', 'Inhalt'],
				rows: [
					['`rid`', 'Request-ID (auch als `X-Fencepost-Request-Id` gesendet)'],
					['`ts`', 'Millisekunden seit der Epoche'],
					['`site`', 'die Option `site`, falls gesetzt'],
					['`ip`, `ua`', 'Client-IP und User-Agent, wie erfasst (Verhalten 1)'],
					['`path`, `method`', 'Pfad und Methode der Anfrage'],
					[
						'`verdict`, `source`, `mode`, `family`, `verified`, `score`, `flagged`',
						'aus der Entscheidung'
					],
					[
						'`charged`',
						'nur bei Pay-per-Crawl-Entscheidungen (Beta): `true` für ein berechnetes Zulassen, sonst `false`'
					],
					['`referer_host`', 'Host eines Referers von einer anderen Website, sonst `""`'],
					[
						'`sample_rate`',
						'für wie viele Anfragen die Zeile steht: `10` bei einem Stichproben-Zulassen, sonst `1`'
					]
				]
			},
			[
				'`referer_host` ist nur der Host eines `http(s)`-Referers – kleingeschrieben, ohne Port, ohne führendes `www.` – und `""`, wenn der Referer auf den Host der Anfrage selbst zeigt. Pfad und Query des Referers kommen nie in ein Event.',
				'Von zehn einfachen Zulassungen wird eine mit `sample_rate: 10` behalten; jedes Nicht-Zulassen, jedes markierte und jedes berechnete Zulassen mit `sample_rate: 1`.',
				'Die Decision-API kürzt `ip` auf das /24- bzw. /48-Präfix und ersetzt `ua` durch einen Hash, bevor etwas gespeichert wird, und bindet die Zeile an die Website der Lizenz. Details unter [Datenschutz & Daten](/docs/privacy#event-rows).'
			]
		]
	},
	{
		heading: 'Pay-per-Crawl (Beta)',
		blocks: [
			'Berechnet die Richtlinie einer Website verifizierten KI-Crawlern Gebühren, antwortet die Decision-API mit HTTP 402 und einem Preis und lässt einen Crawler durch, sobald er erklärt, dass er zahlt (`crawler-max-price` oder `crawler-exact-price`, weitergegeben in `hdr`). Abgerechnet wird noch nichts: „berechnet“ heißt „würde in Rechnung gestellt“.',
			{
				head: ['Entscheidung', 'Durchsetzen', 'Überwachen'],
				rows: [
					[
						'`block` + `status: 402`',
						'mit 402 antworten, mit den zugelassenen `headers` (`crawler-price`, `crawler-error`) und dem `body` von Decide, plus `X-Fencepost-Request-Id`',
						'durchlassen, nichts hinzufügen'
					],
					[
						'`allow` + `charged: true`',
						'durchlassen und die zugelassenen `headers` (`crawler-charged`) an die Antwort hängen',
						'durchlassen, nichts hinzufügen'
					]
				]
			},
			{
				note: 'Aus der `headers`-Map von Decide werden nur unbedenkliche Einträge übernommen: Namen, die `^crawler-[a-z0-9-]{1,48}$` entsprechen (ohne Groß-/Kleinschreibung), Werte aus höchstens 256 druckbaren ASCII-Zeichen (kein CR, LF oder NUL), höchstens 8 Einträge – `Set-Cookie`, `Location`, `Content-Type` und alles andere fällt weg. Der `body` von Decide wird verwendet, wenn er höchstens 2048 Bytes (UTF-8) hat, mit angehängter Request-ID; sonst der Standardtext. Eine Charge-Entscheidung wird nie gecacht. Mit dem Next.js-Wrapper geht ein berechnetes Zulassen als `NextResponse.next()` mit gesetztem `crawler-charged` weiter.'
			}
		]
	},
	{
		heading: 'Bot-freie Analytics (Opt-in)',
		blocks: [
			'Standardmäßig aus. Mit `exposeTrafficClass: true` trägt jede durchgelassene Entscheidung ein grobes `trafficClass` (`human` / `automated`), auch als Header `x-fencepost-traffic`, und `analyticsSnippet(decision)` gibt es für Ihr Analytics-Tag aus. Einrichtung für GA4 und Plausible sowie der Vergleich, der gar keine SDK-Änderung braucht: der [Leitfaden zu bot-freien Analytics](/resources/bot-free-analytics).'
		]
	},
	{
		heading: 'Fail-open-Garantien',
		blocks: [
			[
				'`handle()` **scheitert nie**; jeder interne Fehler endet in einem Zulassen.',
				'Das Melden von Events läuft nebenher, blockiert nie und wirft nie.',
				'Lizenzprobleme (402, Ablauf, nicht erreichbare API) machen das SDK zu einem wirkungslosen Durchreicher mit stündlicher Warnung – Ihre Website bleibt erreichbar, nur ungefiltert.',
				'Anfragen außerhalb von `routes` werden ohne jede Verarbeitung durchgelassen.'
			]
		]
	}
];
