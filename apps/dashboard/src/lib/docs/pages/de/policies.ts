import type { PageText } from './text';

export const policiesDe: PageText = [
	{
		heading: 'Gruppen',
		blocks: [
			'Jede Entscheidung landet in genau einer Richtliniengruppe, abgeleitet aus dem Zweck der Familie und dem Score:',
			{
				head: ['Gruppe', 'wer'],
				rows: [
					[
						'`ai_training`',
						'KI-Crawler mit dem Zweck `training` (Massensammlung für das Training von Modellen)'
					],
					[
						'`ai_search`',
						'KI-Crawler mit dem Zweck `search` (KI-Suche, Indexierung für Antworten)'
					],
					['`ai_agent`', 'KI-Crawler mit dem Zweck `agent` (Abrufe live, vom Nutzer ausgelöst)'],
					['`search_engine`', 'verifizierte klassische Suchmaschinen'],
					[
						'`unverified_automation`',
						'Rohwerkzeuge, gefälschte Bots und unbekannte Clients mit hohem Score'
					],
					['`unknown`', 'alles andere']
				]
			}
		]
	},
	{
		heading: 'Aktionen',
		blocks: [
			{
				head: ['Aktion', 'was das SDK beim Durchsetzen tut'],
				rows: [
					['`allow`', 'durchlassen'],
					['`limit`', '429 + `Retry-After`'],
					[
						'`cache`',
						'durchlassen mit `X-Fencepost-Cache-Hint` (Snapshots auszuliefern ist Sache der Plattform)'
					],
					['`tarpit`', 'verzögern (höchstens 5 s), dann durchlassen'],
					['`block`', '403 (oder der Status aus der Richtlinie) mit kurzem Text samt Request-ID']
				]
			},
			'Eingebaute Standards, wenn eine Richtlinie eine Gruppe auslässt: `search_engine` zulassen, `ai_training` blockieren, `ai_search` drosseln, `ai_agent` zulassen, `unverified_automation` drosseln, `unknown` zulassen.'
		]
	},
	{
		heading: 'Routenregeln',
		blocks: [
			'Routenregeln ersetzen die Standards der Website für passende Pfade. Muster passen genau oder mit einem abschließenden Platzhalter `/*`, der das Präfix und alles darunter trifft. **Die erste passende Route gewinnt.** Regeln prüfen den Pfad ohne Query-String, `/pricing?ref=x` passt also weiter zu einer Regel für `/pricing`.',
			null,
			'Ohne Richtlinie aus der Control Plane nutzt die Decision-API einen eingebauten Standard: überall Überwachen, `/blog/*` gegen KI-Trainings-Crawler durchgesetzt.'
		]
	},
	{
		heading: 'Vorrang',
		blocks: [
			'Für jede Anfrage entscheidet das erste dieser Elemente, das zutrifft, über die Aktion:',
			[
				'**Zulassungsliste** – Einträge nach `ua` oder `ip` (eine einzelne Adresse oder ein CIDR). Lässt immer zu.',
				'**Ausnahme für eine Familie** (`family_actions`) – eine websiteweite Aktion für eine Familien-ID, z. B. `openai:gptbot`. Familien `spoofed:*` treffen nie eine Ausnahme, ein zugelassener Bot lässt also nie seine Imitatoren durch.',
				'**Routenregel** – die erste Route, deren Muster passt, für die Gruppe der Anfrage.',
				'**Standard der Website** – `default_actions` für die Gruppe.'
			],
			'Ausnahmen für Familien setzen Sie in der Ansicht „Blockiert“ des Dashboards, über die Management-API (`POST /api/v1/blocked/action`) oder den [MCP-Server](/docs/mcp). Jede Änderung kompiliert eine neue Richtlinienversion und schreibt einen Eintrag ins Audit-Log.'
		]
	},
	{
		heading: 'Überwachen oder Durchsetzen',
		blocks: [
			'Der Modus kommt aus `default_mode` und lässt sich je Route ersetzen (`mode` an einer Routenregel; leer übernimmt den Standard). Bei `monitor` setzt die Decision-API den Status auf 200, und das SDK protokolliert die Entscheidung, lässt die Anfrage aber durch. Bei `enforce` setzt das SDK sie um.',
			'Das SDK folgt dem Modus einer Routenregel (oder `default_mode`, wenn die Regel ihn leer lässt): Jede Entscheidung trägt ihn, und er hat Vorrang vor der SDK-Option `mode`. Diese Option ist nur der Standard für Entscheidungen ohne API – Fast-Path- und fail-open-Entscheidungen –, daher wirkt das Umstellen einer Route auf Durchsetzen hier ohne neues Deployment: innerhalb von etwa zwei Minuten (die Richtlinie kompiliert innerhalb von 60 Sekunden, und Entscheidungen, die das SDK unter dem alten Modus gecacht hat, laufen in weiteren 60 ab).',
			{
				note: 'Die einzige lokale Ausnahme ist `mode: "off"`: Das SDK tut dann gar nichts (keine API-Aufrufe, keine Events), egal was die Richtlinie sagt. Das ist der Notschalter – setzen Sie `FENCEPOST_MODE=off` und rollen Sie neu aus oder starten Sie neu, um Fencepost ganz aus dem Pfad zu nehmen.'
			}
		]
	},
	{
		heading: 'Client-Challenge',
		blocks: [
			'Eine Website-Richtlinie kann enthalten:',
			null,
			[
				'Fehlt sie – der Standard –, wird nie ein Besucher herausgefordert. Leere `routes` bedeuten jede Route.',
				'Herausgefordert werden nur Anfragen auf einer passenden Route, die im unsicheren Bereich (20–60) liegen.',
				'`difficulty` ist die Zahl der führenden Null-Bits; 16 sind einige Millisekunden Rechenzeit im Browser.',
				'Herausgefordert werden nur HTML-Navigationen – nie ein API-Aufruf oder ein Asset –, höchstens einmal je Navigation und nie im Überwachungsmodus.'
			]
		]
	},
	{
		heading: 'robots.txt',
		blocks: [
			'`GET /api/v1/sites/{id}/robots.txt` liefert `Disallow`-Zeilen für die Familien, die die aktive Richtlinie blockiert, damit höfliche Crawler eine stimmige Antwort bekommen.'
		]
	}
];
