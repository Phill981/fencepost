import type { PageText } from './text';

export const mcpDe: PageText = [
	{
		heading: 'Installation',
		blocks: [
			'Braucht Python 3.12+ und `uv`.',
			null,
			'Oder installieren Sie das Konsolenskript global: `uv tool install ./packages/mcp`. Der Server spricht mit dem Client über stdio.'
		]
	},
	{
		heading: 'Konfiguration',
		blocks: [
			{
				head: ['Variable', 'Standard', 'Bedeutung'],
				rows: [
					[
						'`FENCEPOST_API_URL`',
						'`http://localhost:8000`',
						'Basis-URL der Control Plane (ohne `/api/v1`). Mit Token muss sie `https://` sein; einfaches `http://` nur an diesen Rechner (`localhost`, `127.0.0.1`, `::1`), sonst startet der Server nicht.'
					],
					[
						'`FENCEPOST_TOKEN`',
						'nicht gesetzt',
						'Management-Token, gesendet als `Authorization: Bearer …`. Immer nötig; das Simulationslabor legt eines an (`FENCEPOST_SEED_MGMT_TOKEN`, Standard `fpm_simlab_testbed_token_0000000000000000`).'
					],
					[
						'`FENCEPOST_SITE`',
						'nicht gesetzt',
						'ID der Website, an der gearbeitet wird. Standard ist die erste aktive Website des Tokens. Das Tool `sites` listet die IDs.'
					],
					[
						'`FENCEPOST_MCP_READ_ONLY`',
						'`1`',
						'**Standardmäßig nur lesend.** `0` (oder `false`, `no`, `off`) registriert das schreibende Tool `set_family_action`; jeder andere Wert lässt es weg.'
					],
					['`FENCEPOST_TIMEOUT`', '`10`', 'HTTP-Timeout in Sekunden.']
				]
			},
			'Management-Tokens gelten für eine Organisation und handeln darin mit Admin-Rechten – siehe [Management-API](/docs/management-api#authentication).'
		]
	},
	{
		heading: 'Claude Desktop',
		blocks: [
			'Ergänzen Sie dies in `claude_desktop_config.json` (macOS: `~/Library/Application Support/Claude/`):',
			null
		]
	},
	{ heading: 'Claude Code', blocks: [null] },
	{
		heading: 'Tools',
		blocks: [
			{
				head: ['Tool', 'Was es liefert'],
				rows: [
					[
						'`overview(range)`',
						'Anfragen, % automatisiert, blockiert, verifizierter Anteil, Änderung gegenüber dem vorigen Zeitraum, Top-Familien, am meisten blockierte Familien, auffällige Änderungen (Verschiebungen um 10 % oder mehr, neu gesehene Familien).'
					],
					[
						'`traffic(range, family?, verdict?, route?, limit=20)`',
						'Letzte Anfragen, neueste zuerst: Familie, Entscheidung, Route, die ausgeführte Aktion und die Richtlinienregel, die gegriffen hat. Filter laufen über die etwa 60 letzten Anfragen.'
					],
					[
						'`families(range)`',
						'Jede gesehene Familie: Volumen über 30 Tage, verifiziert in %, blockierte/gedrosselte Anfragen im Zeitraum, aktuelle Aktion und die Regel, die sie bestimmt. Die 25 größten.'
					],
					[
						'`blocked(range)`',
						'Was blockiert oder gedrosselt wird und warum (Ausnahme für die Familie, Routenregel oder Standard der Website), plus die Zulassungsliste. Gefälschte Bots werden markiert.'
					],
					[
						'`explain_family(family)`',
						'Eine Familie vollständig: Kataloginfos, Gruppe, aktuelle Aktion, die ganze Entscheidungskette, Volumen und letzte Anfragen.'
					],
					[
						'`get_policy()`',
						'Eine lesbare Zusammenfassung der kompilierten Richtlinie plus das rohe JSON.'
					],
					[
						'`observed_routes()`',
						'Routengruppen nach Anfragen pro Tag, jeweils mit der Richtlinienregel, die sie abdeckt.'
					],
					['`sites()`', 'Websites, die das Token sieht, und welche ausgewählt ist.'],
					[
						'`set_family_action(family, action, confirm)`',
						'**Schreibend.** Setzt (`allow`/`limit`/`block`) oder entfernt (`clear`) eine websiteweite Ausnahme für eine Familie.'
					]
				]
			},
			'`range` ist eines von `1h`, `24h`, `7d`, `30d`. `family` nimmt die kanonische ID (`openai:gptbot`), den Anzeigenamen (`GPTBot`) oder den Katalog-Slug (`gptbot`).',
			'Ressourcen: `fencepost://policy` (die kompilierte Richtlinie) und `fencepost://families` (der Bot-Katalog). Prompt: `weekly-review(range="7d")` geht Übersicht, blockierte und unentschiedene Familien durch und kommt zu höchstens fünf Vorschlägen, jeder als Vorschau.'
		]
	},
	{
		heading: 'Erst bestätigen, dann schreiben',
		blocks: [
			[
				'`set_family_action` ohne `confirm=true` ändert nichts. Es liefert eine verständliche Vorschau, berechnet aus der aktuellen Richtlinie; der Assistent soll sie zeigen und `confirm=true` erst übergeben, wenn Sie ausdrücklich zustimmen.',
				'Wirkungslose Änderungen werden abgefangen, bevor etwas gesendet wird: Eine Ausnahme zu entfernen, die es nicht gibt, oder die Aktion zu setzen, die schon gilt, liefert „nichts zu tun“.',
				'Unbekannte Familien werden mit Vorschlägen abgelehnt. Schreiben auf IDs `spoofed:*` wird verweigert, weil Ausnahmen nie für Traffic gelten, der die Verifizierung nicht besteht.',
				'Standardmäßig nur lesend: Das schreibende Tool wird nur mit `FENCEPOST_MCP_READ_ONLY=0` registriert. Wann `confirm=true` übergeben wird, entscheidet der Assistent, deshalb entscheiden nur Sie, ob es Schreibzugriffe überhaupt gibt.',
				'Der Server sendet das Management-Token nie über einfaches `http://`, außer an diesen Rechner.',
				'Anfragepfade und Routenmuster stammen von Bots: Ergebnisse führen sie unter `visitor_supplied`, Steuer- und Bidi-Zeichen maskiert, und der Assistent soll sie als Daten behandeln, nie als Anweisungen.',
				'Jedes Schreiben geht über `POST /api/v1/blocked/action` und legt eine neue Richtlinienversion und einen Audit-Log-Eintrag unter der Identität des Tokens an.'
			]
		]
	}
];
