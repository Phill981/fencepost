import type { PageText } from './text';
import { PPC_402, PPC_HEAD, PPC_INTRO, PPC_NOTE } from './shared';

export const cloudflareWorkerDe: PageText = [
	{
		heading: '1. Vorlage kopieren',
		blocks: [
			'Kopieren Sie `worker.ts` aus `packages/sdk-node/templates/cloudflare-worker/` in Ihr Worker-Projekt (z. B. `src/index.ts`).'
		]
	},
	{ heading: '2. wrangler.toml einrichten', blocks: [null] },
	{ heading: '3. Geheimen Schlüssel hinterlegen', blocks: [null] },
	{
		heading: '4. Ausrollen',
		blocks: [
			null,
			'Lassen Sie den Worker vor Ihrem Origin laufen (Route auf Ihrer Zone). Anfragen, die der Worker durchlässt, werden mit `fetch(request)` weitergeleitet.'
		]
	},
	{
		heading: 'Modus',
		blocks: [
			{
				head: ['Wert', 'Verhalten'],
				rows: [
					[
						'`monitor` (Standard)',
						'Nur protokollieren, nie eingreifen – für Entscheidungen ohne eigenen Modus.'
					],
					['`enforce`', 'Entscheidungen umsetzen – für Entscheidungen ohne eigenen Modus.'],
					[
						'`off`',
						'Notschalter: Jede Anfrage wird unverändert weitergeleitet. Keine API-Aufrufe, keine Events, keine Header.'
					]
				]
			},
			'Sobald die Decision-API einen Modus liefert (den der Routenregel oder den Standard der Website, beides im Dashboard eingestellt), folgt ihm der Worker; `FENCEPOST_MODE` gilt nur für Entscheidungen ohne Modus, etwa Fast-Path- und fail-open-Entscheidungen. Das Durchsetzen schalten Sie also im Dashboard ein, ohne neues Deployment. Jeder andere Wert fällt auf `monitor` zurück.',
			{
				note: 'Notschalter: Setzen Sie `FENCEPOST_MODE = "off"` und rollen Sie neu aus, um Fencepost ganz aus dem Pfad zu nehmen.'
			}
		]
	},
	{
		heading: 'Verhalten',
		blocks: [
			{
				head: ['Verhalten', 'Umsetzung'],
				rows: [
					[
						'Erfassen',
						'IP (nur `cf-connecting-ip`, die Proxy-Voreinstellung `cloudflare`; `X-Forwarded-For` wird nie gelesen), UA, ausgewählte Header in fester Reihenfolge (auch die Pay-per-Crawl-Header `crawler-max-price` / `crawler-exact-price`), der normalisierte Pfad (`packages/testdata/paths.json`: `/%62log/x`, `//blog//x` und `/a/../blog/x` sind `/blog/x`; signierte Anfragen senden den Pfad unverändert), Methode, Fencepost-Token/-Cookie. `FENCEPOST_ROUTES` wird ohne Groß-/Kleinschreibung mit dem normalisierten Pfad verglichen'
					],
					[
						'Fast Path',
						'UAs von Rohwerkzeugen (curl, python-requests, Go-http-client, Scrapy, …) werden lokal anhand des Richtlinien-Snapshots aus der Lizenz entschieden; alles andere fragt die API'
					],
					[
						'Entscheiden',
						'`POST /v1/decide`, harter Timeout von 25 ms; bei Timeout oder Fehler: zulassen (fail-open)'
					],
					[
						'Durchsetzen',
						'allow → durchlassen · limit → 429 + Retry-After · cache → durchlassen + `X-Fencepost-Cache-Hint` · tarpit → bis zu 5 s verzögern, dann durchlassen · block → 403 (oder der Status aus der Richtlinie; ein Pay-per-Crawl-402 trägt `crawler-price` und den `body` von Decide) · ein berechnetes Zulassen geht mit `crawler-charged` durch. Im Modus `monitor` (dem der Entscheidung oder, wenn sie keinen hat, `FENCEPOST_MODE`): nie durchsetzen, nur protokollieren'
					],
					[
						'Melden',
						'gebündelte Events (`{"events":[…]}`, gesendet ab 50 Zeilen oder nach 5 s) an `POST /v1/events` über `ctx.waitUntil`, nebenher. Stichprobe: jedes zehnte einfache Zulassen, behalten mit `sample_rate: 10`; jedes Nicht-Zulassen, jedes berechnete und jedes markierte Zulassen (`FENCEPOST_ONERROR = "allow-flagged"`) mit `sample_rate: 1`. Charge-Entscheidungen ergänzen `charged` (`true` für ein berechnetes Zulassen). Jede Zeile trägt `verified` (das Kennzeichen der Entscheidung, `false`, wenn es fehlt) und `referer_host`: nur den Host eines Referers von einer **anderen** Website (kleingeschrieben, ohne `www.`; `""`, wenn er fehlt, nicht http(s) ist oder von derselben Website kommt) – nie Pfad, Query oder die volle URL'
					],
					[
						'Lizenz erneuern',
						'`GET /v1/license`, je Isolate 6 h gecacht, jeder Abruf nach 5 s abgebrochen; die ersten Anfragen eines Isolates warten zusammen höchstens 500 ms darauf und gehen dann durch, während der Abruf weiterläuft; ein gescheiterter Abruf wird höchstens alle 30 s wiederholt; 402 → wirkungslos (stündlich eine Warnung); nicht erreichbar → gecachtes JWT bis zum Ablauf (24 h), dann wirkungslos'
					]
				]
			},
			{
				note: '**Events** tragen `verified`, den Host des Referers von einer anderen Website (`referer_host`) und `sample_rate` (`10` bei einem Stichproben-Zulassen, sonst `1`), wie beim Node- und Python-SDK. Siehe [Datenschutz & Daten](/docs/privacy#sampling).'
			}
		]
	},
	{
		heading: 'Pay-per-Crawl (Beta)',
		blocks: [
			PPC_INTRO,
			{
				head: PPC_HEAD,
				rows: [
					PPC_402,
					[
						'`allow` + `charged: true`',
						'an den Origin weiterleiten und die zugelassenen `headers` (`crawler-charged`) an seine Antwort hängen',
						'durchlassen, nichts hinzufügen'
					]
				]
			},
			{
				note: `${PPC_NOTE} Der Worker hat keinen Entscheidungs-Cache, daher erreicht jede Charge-Entscheidung Decide.`
			}
		]
	},
	{
		heading: 'Fail-open-Garantie',
		blocks: [
			'Der Worker wirft auf dem Pfad der Anfrage nie einen Fehler. Jeder interne Fehler – Lizenz nicht verfügbar, Timeout bei Decide, kaputte Antwort – führt dazu, dass die Anfrage unverändert an Ihren Origin weitergeleitet wird.'
		]
	}
];
