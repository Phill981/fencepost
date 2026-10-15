import type { Translation } from '../types';

/** Monitor → enforce suggestion wizard. */
export const en = {
	'wizard.kind.content': 'content',
	'wizard.kind.api': 'api',
	'wizard.kind.asset': 'asset/feed',
	'wizard.kind.other': 'other',
	'wizard.kind.default': 'site defaults',
	'wizard.perDay': '~{n} req/day',
	'wizard.evidence': '{volume}, {pct} {noun}',
	'wizard.baseline': {
		one: 'baseline for {count} observed route without its own rule, ~{n} req/day',
		other: 'baseline for {count} observed routes without their own rule, ~{n} req/day'
	},
	'wizard.baselineAll': 'baseline for every route without its own rule',
	'wizard.step0': 'What we observed',
	'wizard.step1': 'Suggested rules',
	'wizard.step2': 'Review & publish',
	'wizard.open': 'Suggest policies',
	'wizard.close': 'Close wizard',
	'wizard.steps': 'Wizard steps',
	'wizard.stepOf': 'Step {n} of {total}',
	'wizard.intro1': 'Suggestions are',
	'wizard.introRule': 'rule-based',
	'wizard.intro2':
		'from your observed traffic — simple documented rules per route shape, no ML. Review and edit everything before publishing.',
	'wizard.dismissIntro': 'Dismiss intro',
	'wizard.dismiss': 'Dismiss',
	'wizard.loading': 'Loading observed traffic…',
	'wizard.empty': 'No observed traffic yet',
	'wizard.emptyBody':
		'The wizard suggests policies from the routes your SDK reports. Install the SDK and let it monitor for a day or two, then come back.',
	'wizard.lede0':
		'{n} route patterns seen in your traffic, by volume. The group mix per route is an estimate derived from your site-wide family volumes.',
	'wizard.route': 'Route',
	'wizard.shape': 'Shape',
	'wizard.reqDay': 'Req/day',
	'wizard.who': 'Who hits it (est.)',
	'wizard.lede1': {
		one: "{count} suggestion — adjust any action or remove rows you don't want. Nothing is applied until step 3.",
		other:
			"{count} suggestions — adjust any action or remove rows you don't want. Nothing is applied until step 3."
	},
	'wizard.allRemoved': 'All suggestions removed — go back to start over, or close.',
	'wizard.modeLegend': 'Monitor or enforce?',
	'wizard.keep': 'Keep monitoring',
	'wizard.keepBody':
		'(recommended) — new rules land in monitor mode and log "would have" decisions. Our recommendation: enforce the content routes after ~7 days of data.',
	'wizard.enforce': 'Enforce now',
	'wizard.enforceBody':
		'— the site switches to enforce and the suggested rules take effect immediately.',
	'wizard.changes': 'What publishing changes',
	'wizard.noChanges': 'No changes — the current policy already matches these suggestions.',
	'wizard.publishing': 'Publishing…',
	'wizard.siteDefaults': 'Site defaults',
	'wizard.removeSuggestion': 'Remove suggestion {name}'
};

export const de: Translation<typeof en> = {
	'wizard.kind.content': 'Inhalt',
	'wizard.kind.api': 'API',
	'wizard.kind.asset': 'Asset/Feed',
	'wizard.kind.other': 'Sonstiges',
	'wizard.kind.default': 'Standardrichtlinie',
	'wizard.perDay': '~{n} Anfr./Tag',
	'wizard.evidence': '{volume}, {pct} {noun}',
	'wizard.baseline': {
		one: 'Basis für {count} beobachtete Route ohne eigene Regel, ~{n} Anfr./Tag',
		other: 'Basis für {count} beobachtete Routen ohne eigene Regel, ~{n} Anfr./Tag'
	},
	'wizard.baselineAll': 'Basis für jede Route ohne eigene Regel',
	'wizard.step0': 'Was wir beobachtet haben',
	'wizard.step1': 'Vorgeschlagene Regeln',
	'wizard.step2': 'Prüfen & veröffentlichen',
	'wizard.open': 'Richtlinien vorschlagen',
	'wizard.close': 'Assistent schließen',
	'wizard.steps': 'Schritte des Assistenten',
	'wizard.stepOf': 'Schritt {n} von {total}',
	'wizard.intro1': 'Die Vorschläge sind',
	'wizard.introRule': 'regelbasiert',
	'wizard.intro2':
		'und stammen aus Ihrem beobachteten Traffic – einfache, dokumentierte Regeln je Routentyp, kein ML. Prüfen und bearbeiten Sie alles vor dem Veröffentlichen.',
	'wizard.dismissIntro': 'Einführung ausblenden',
	'wizard.dismiss': 'Ausblenden',
	'wizard.loading': 'Beobachteter Traffic wird geladen …',
	'wizard.empty': 'Noch kein beobachteter Traffic',
	'wizard.emptyBody':
		'Der Assistent schlägt Richtlinien anhand der Routen vor, die Ihr SDK meldet. Installieren Sie das SDK, lassen Sie es ein, zwei Tage überwachen und kommen Sie dann wieder.',
	'wizard.lede0':
		'{n} Routenmuster in Ihrem Traffic, nach Volumen. Der Gruppen-Mix je Route ist eine Schätzung auf Basis der Familienvolumen Ihrer gesamten Website.',
	'wizard.route': 'Route',
	'wizard.shape': 'Typ',
	'wizard.reqDay': 'Anfr./Tag',
	'wizard.who': 'Wer sie abruft (geschätzt)',
	'wizard.lede1': {
		one: '{count} Vorschlag – passen Sie Aktionen an oder entfernen Sie Zeilen, die Sie nicht möchten. Angewendet wird erst in Schritt 3.',
		other:
			'{count} Vorschläge – passen Sie Aktionen an oder entfernen Sie Zeilen, die Sie nicht möchten. Angewendet wird erst in Schritt 3.'
	},
	'wizard.allRemoved':
		'Alle Vorschläge entfernt – gehen Sie zurück, um neu zu beginnen, oder schließen Sie den Assistenten.',
	'wizard.modeLegend': 'Überwachen oder durchsetzen?',
	'wizard.keep': 'Weiter überwachen',
	'wizard.keepBody':
		'(empfohlen) – neue Regeln starten im Überwachungsmodus und protokollieren „würde“-Entscheidungen. Unsere Empfehlung: Inhaltsrouten nach etwa 7 Tagen Daten durchsetzen.',
	'wizard.enforce': 'Jetzt durchsetzen',
	'wizard.enforceBody':
		'– die Website wechselt auf Durchsetzen und die vorgeschlagenen Regeln gelten sofort.',
	'wizard.changes': 'Was die Veröffentlichung ändert',
	'wizard.noChanges':
		'Keine Änderungen – die aktuelle Richtlinie entspricht diesen Vorschlägen bereits.',
	'wizard.publishing': 'Wird veröffentlicht …',
	'wizard.siteDefaults': 'Standardrichtlinie',
	'wizard.removeSuggestion': 'Vorschlag {name} entfernen'
};
