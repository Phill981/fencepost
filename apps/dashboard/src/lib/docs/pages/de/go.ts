import type { PageText } from './text';
import {
	DECISION_ROWS,
	EVENTS_HEAD,
	EVENTS_INTRO,
	FAIL_OPEN_LICENSE,
	MODE_ROW,
	PPC_402,
	PPC_HEAD,
	PPC_INTRO,
	PPC_NOTE,
	ROW_CHARGED,
	ROW_IP_UA_1,
	ROW_PATH,
	ROW_REFERER,
	ROW_RID,
	ROW_SAMPLE,
	ROW_TS_MS,
	ppcCharged,
	proxiesIntro
} from './shared';

export const goDe: PageText = [
	{ heading: 'Installation', blocks: [null] },
	{
		heading: 'Middleware einbinden',
		blocks: [
			null,
			'`Middleware` hat die übliche Form `func(http.Handler) http.Handler` und passt damit direkt in chi (`r.Use(fp.Middleware)`), gorilla/mux und alles andere, was auf `net/http` aufbaut.',
			{
				note: 'Beginnen Sie mit `Mode: "monitor"` und stellen Sie Routen im Dashboard auf Durchsetzen, sobald Sie den Entscheidungen vertrauen – ohne neues Deployment: Der Modus der Decision-API hat immer Vorrang vor `Mode`. Siehe [Erste Schritte](/docs/getting-started#enforce).'
			}
		]
	},
	{
		heading: 'Nur entscheiden',
		blocks: [
			'Will Ihr Framework die Entscheidung, aber nicht das Durchsetzen, rufen Sie `Decide` und `Apply` selbst auf. `Decide` meldet einen Tarpit als `d.Plan.Delay` und wartet nicht; das Warten übernimmt `Apply`. `Middleware` ist `Decide` gefolgt von `Apply`.',
			null,
			{
				head: ['Feld von `Decision`', 'Bedeutung'],
				rows: [
					['`Verdict`', DECISION_ROWS.verdict],
					[
						'`RequestID`',
						'ULID-artige Kennung, als `rid` an die API gesendet und in `X-Fencepost-Request-Id` zurückgegeben'
					],
					['`Mode`', DECISION_ROWS.mode],
					['`Enforced`', 'ob `Plan` eine Durchsetzung abbildet'],
					['`Source`', DECISION_ROWS.source],
					['`Plan`', '`{Kind: pass|respond, Headers, Status, Body, Delay}`'],
					['`Flagged`', 'gesetzt, wenn `OnError: "allow-flagged"` gegriffen hat'],
					[
						'`Charged`',
						'Pay-per-Crawl (Beta): `nil` außer bei Charge-Entscheidungen, `true` für ein berechnetes Zulassen'
					],
					['`Score`, `Family`, `Verified`, `TTL`, `Reason`', 'wie von der API geliefert']
				]
			},
			'Ein lauffähiger Server liegt in `packages/sdk-go/examples/basic`:',
			null
		]
	},
	{
		heading: 'Konfiguration',
		blocks: [
			{
				head: ['Feld', 'Standard', 'Beschreibung'],
				rows: [
					[
						'`Key`',
						'—',
						'Geheimer Fencepost-Schlüssel. Fehlt er, warnt das SDK einmal und tut nichts.'
					],
					[
						'`APIURL`',
						'`$FENCEPOST_API_URL` oder `https://api.fencepost.dev`',
						'Basis-URL der API.'
					],
					['`Site`', '—', 'Website-Kennung, die mit Decide- und Event-Aufrufen gesendet wird.'],
					['`Mode`', '`"monitor"`', MODE_ROW],
					[
						'`Routes`',
						'alle',
						'Routenmuster. Anfragen, die zu keinem passen, gehen **ohne** Verarbeitung durch. Verglichen ohne Groß-/Kleinschreibung mit dem normalisierten Pfad (`/%62log/x`, `//blog//x` und `/a/../blog/x` sind `/blog/x`).'
					],
					[
						'`OnError`',
						'`"allow"`',
						'Was bei Timeout oder Fehler von Decide geschieht: `"allow"` oder `"allow-flagged"`, das `X-Fencepost-Flagged: 1` setzt.'
					],
					['`TarpitDelay`', '`2s`', 'Verzögerung beim Tarpit, höchstens 5 s.'],
					[
						'`TrustedProxies`',
						'`nil`',
						'Proxys, deren `X-Forwarded-For`-Einträgen geglaubt wird: CIDRs, Adressen, `"loopback"`, `"private"` oder eine Plattform (`"cloudflare"`, `"vercel"`, `"fly"`, `"netlify"`). Siehe [Client-IP und Proxys](#client-ip-and-proxies).'
					],
					[
						'`TrustProxy`',
						'`false`',
						'Veraltete Kurzform für `TrustedProxies: []string{"loopback", "private"}` (von rechts gelesen; nicht mehr der linke Eintrag); wird ignoriert, wenn `TrustedProxies` gesetzt ist.'
					],
					[
						'`MaxCacheEntries`',
						'`10000`',
						'Obergrenze des LRU-Caches für Entscheidungen (je `ip`, `ua`, Methode und normalisiertem Pfad).'
					],
					[
						'`ReadyTimeout`',
						'`500ms`',
						'Wie lange die ersten Anfragen nach `New` auf die Start-Lizenz warten.'
					],
					['`FlushInterval`', '`5s`', 'Intervall, in dem gebündelte Events gesendet werden.'],
					['`LicenseRefresh`', '`6h`', 'Intervall für das Erneuern der Lizenz.'],
					[
						'`LicenseRetry`',
						'`5s`',
						'Erste Wartezeit bis zum erneuten Versuch, solange noch keine Lizenz vorliegt; sie verdoppelt sich je Versuch, höchstens 5 min, ±20 %.'
					],
					[
						'`DisableKeepAlive`',
						'`false`',
						'Schaltet das Keep-alive ohne Traffic aus (README „Keep-alive (idle sites)“).'
					],
					['`KeepAliveInterval`', '`5m`', 'Intervall des Keep-alive ohne Traffic.'],
					[
						'`HTTPClient`',
						'Client mit Pool',
						'Client für API-Aufrufe. Jeder Aufruf hat seine eigene Frist.'
					],
					['`Logf`', '`log.Printf`', 'Wohin Warnungen gehen.']
				]
			},
			'Maßgeblich ist der Modus je Route im Dashboard: Sobald eine Entscheidung der API einen Modus trägt (den der passenden Routenregel oder den Standard der Website), folgt ihm das SDK; `Mode` gilt nur für Entscheidungen ohne Modus – Fast-Path- und fail-open-Entscheidungen. Das ist dieselbe Regel wie im Node- und Python-SDK.',
			{
				note: 'Notschalter: Verbinden Sie `Mode` mit einer Umgebungsvariablen (`Mode: os.Getenv("FENCEPOST_MODE")`, nicht gesetzt bedeutet `"monitor"`), setzen Sie dann `FENCEPOST_MODE=off` und starten Sie neu. `Middleware` gibt dann `next` selbst zurück: keine Lizenz-Goroutine, keine Decide-Aufrufe, keine Events, keine Header.'
			}
		]
	},
	{
		heading: 'Client-IP und Proxys',
		blocks: [
			proxiesIntro('TrustedProxies', '`r.RemoteAddr`'),
			null,
			{
				note: 'Nicht gesetzt (`nil`, der Standard): nur die Socket-Gegenstelle, kein Header wird gelesen. **Geändert:** Das veraltete `TrustProxy: true` bedeutet jetzt `loopback` + `private`, von rechts gelesen; bisher nahm es den linken Eintrag von `X-Forwarded-For`, den jeder Client setzen kann. Plattform-Header zählen nur aus den veröffentlichten Bereichen der Plattform, über einen vertrauten Proxy oder ohne Socket-Adresse. Das SDK schreibt über `Logf` eine Warnung, wenn eine Anfrage `X-Forwarded-For` mitbringt und `TrustedProxies` nil ist. Ein leeres, nicht-nil Slice vertraut niemandem.'
			}
		]
	},
	{ heading: 'Routenmuster', blocks: [null] },
	{
		heading: 'Events und Datenschutz',
		blocks: [
			EVENTS_INTRO,
			{
				head: EVENTS_HEAD,
				rows: [
					ROW_RID,
					ROW_TS_MS,
					['`site`', '`Config.Site`, falls gesetzt'],
					ROW_IP_UA_1,
					ROW_PATH,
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
				note: '**Referer und Stichproben** folgen denselben Regeln wie im Node- und Python-SDK: Nur der Host eines Referers von einer anderen Website wird behalten, und ein Stichproben-Zulassen trägt `sample_rate: 10`, damit Zählungen gewichtet bleiben. Siehe [Datenschutz & Daten](/docs/privacy#sampling).'
			},
			'Von zehn einfachen Zulassungen wird eine behalten; jedes Nicht-Zulassen, jedes markierte und jedes berechnete Zulassen wird behalten. Die Decision-API kürzt `ip` auf das /24- bzw. /48-Präfix und ersetzt `ua` durch einen Hash, bevor etwas gespeichert wird, und bindet die Zeile an die Website der Lizenz. Details unter [Datenschutz & Daten](/docs/privacy#event-rows).'
		]
	},
	{
		heading: 'Pay-per-Crawl (Beta)',
		blocks: [
			PPC_INTRO,
			{
				head: PPC_HEAD,
				rows: [PPC_402, ppcCharged('die Antwort (`Plan.Headers`, von `Apply` gesetzt)')]
			},
			{ note: `${PPC_NOTE} Das Namensmuster ist als \`DecideHeaderNamePattern\` exportiert.` }
		]
	},
	{
		heading: 'Fail-open-Garantien',
		blocks: [
			[
				'`Decide`, `Apply` und der SDK-Teil von `Middleware` laufen unter `recover()`: Jede interne Panic und jeder Fehler wird zu einem Zulassen. Panics aus **Ihrem** Handler werden nicht verschluckt.',
				'Hintergrund-Goroutinen (Lizenz erneuern, Events senden) fangen ebenfalls ab und können den Prozess nie zum Absturz bringen.',
				'Das Melden von Events läuft nebenher; ist die Warteschlange voll, werden Events verworfen, statt eine Anfrage aufzuhalten.',
				FAIL_OPEN_LICENSE,
				'Anfragen außerhalb von `Routes` gehen ohne jede Verarbeitung durch. `Close()` ist idempotent; ein geschlossener Client lässt alles durch.'
			]
		]
	}
];
