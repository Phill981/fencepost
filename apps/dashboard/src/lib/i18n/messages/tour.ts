import type { Translation } from '../types';

/** First-login tour of the dashboard ($lib/tour): the coach-mark cards and chrome. */
export const en = {
	'tour.dialog': 'Dashboard tour',
	'tour.counter': 'Step {n} of {total}',
	'tour.announce': 'Step {n} of {total}: {title}',
	'tour.next': 'Next',
	'tour.back': 'Back',
	'tour.skip': 'Skip tour',
	'tour.finish': 'Done',
	'tour.replay': 'Replay tour',
	'tour.keys': 'Enter next · Esc ends',
	'nav.help': 'Help',
	'nav.docs': 'Docs',
	'tour.site.title': 'Your sites',
	'tour.site.body':
		'Every screen shows one site. Switch here when you add more; each site has its own key, policy and alerts.',
	'tour.tiles.title': 'The ten-second answer',
	'tour.tiles.body':
		'How much of your traffic is automated, how much was blocked, and how many unverified bots showed up — with the change against the previous period.',
	'tour.chart.title': 'Who is hitting you, over time',
	'tour.chart.body':
		'Every request is classified: humans, verified search, verified AI crawlers, unverified automation. Click a bar to open those requests in Traffic.',
	'tour.traffic.title': 'Traffic',
	'tour.traffic.body':
		'One row per request with family, verdict, route and score. Filters narrow it down; a row opens the drawer with the signals and the policy that fired.',
	'tour.policies.title': 'Policies: the one decision that matters',
	'tour.policies.body':
		'Every site starts in monitor mode: nothing is blocked until you flip this switch to enforce. Until then the dashboard shows what would have happened.',
	'tour.bots.title': 'Bots',
	'tour.bots.body':
		'One row per operator family with its purpose and whether it is verified. Recommendations at the top suggest an action per family; the dropdown applies it.',
	'tour.alerts.title': 'Alerts',
	'tour.alerts.body':
		'Rules for new families, spikes and block rates, delivered by email or Slack. System alerts are on from day one.',
	'tour.billing.title': 'Billing',
	'tour.billing.body':
		'Your plan, the monthly usage meter and a spend cap. Upgrades, invoices and the payment method live here.',
	'tour.settings.title': 'Settings',
	'tour.settings.body':
		'Invite your team and set roles. The data region of each site (EU or US) is chosen here too.',
	'tour.done.title': 'Waiting for your first event?',
	'tour.done.body':
		'The Install page shows the SDK snippet, your site key and whether the SDK has reported in. The docs cover every framework.',
	'tour.done.install': 'Open Install',
	'tour.done.docs': 'Read the docs'
};

export const de: Translation<typeof en> = {
	'tour.dialog': 'Dashboard-Tour',
	'tour.counter': 'Schritt {n} von {total}',
	'tour.announce': 'Schritt {n} von {total}: {title}',
	'tour.next': 'Weiter',
	'tour.back': 'Zurück',
	'tour.skip': 'Tour überspringen',
	'tour.finish': 'Fertig',
	'tour.replay': 'Tour wiederholen',
	'tour.keys': 'Enter weiter · Esc beendet',
	'nav.help': 'Hilfe',
	'nav.docs': 'Doku',
	'tour.site.title': 'Ihre Websites',
	'tour.site.body':
		'Jeder Bildschirm zeigt eine Website. Wechseln Sie hier, sobald Sie weitere anlegen; jede Website hat eigenen Site-Key, eigene Richtlinie und Alarme.',
	'tour.tiles.title': 'Die Antwort in zehn Sekunden',
	'tour.tiles.body':
		'Wie viel Ihres Traffics automatisiert ist, wie viel blockiert wurde und wie viele nicht verifizierte Bots aufgetaucht sind – mit der Veränderung zum Vorzeitraum.',
	'tour.chart.title': 'Wer Sie trifft, im Zeitverlauf',
	'tour.chart.body':
		'Jede Anfrage wird klassifiziert: Menschen, verifizierte Suche, verifizierte KI-Crawler, nicht verifizierte Automatisierung. Ein Klick auf einen Balken öffnet diese Anfragen im Traffic.',
	'tour.traffic.title': 'Traffic',
	'tour.traffic.body':
		'Eine Zeile pro Anfrage mit Bot-Familie, Entscheidung, Route und Score. Filter grenzen ein; eine Zeile öffnet die Seitenleiste mit den Signalen und der Richtlinie, die gegriffen hat.',
	'tour.policies.title': 'Richtlinien: die eine Entscheidung, die zählt',
	'tour.policies.body':
		'Jede Website startet im Überwachungsmodus: Nichts wird blockiert, bis Sie diesen Schalter auf Durchsetzen stellen. Bis dahin zeigt das Dashboard, was passiert wäre.',
	'tour.bots.title': 'Bots',
	'tour.bots.body':
		'Eine Zeile pro Betreiber-Familie mit Zweck und Verifizierung. Die Empfehlungen oben schlagen pro Familie eine Aktion vor; das Dropdown wendet sie an.',
	'tour.alerts.title': 'Alarme',
	'tour.alerts.body':
		'Regeln für neue Familien, Spitzen und Blockraten, zugestellt per E-Mail oder Slack. Systemalarme sind vom ersten Tag an aktiv.',
	'tour.billing.title': 'Abrechnung',
	'tour.billing.body':
		'Ihr Tarif, der monatliche Nutzungszähler und ein Ausgabenlimit. Upgrades, Rechnungen und die Zahlungsmethode finden Sie hier.',
	'tour.settings.title': 'Einstellungen',
	'tour.settings.body':
		'Laden Sie Ihr Team ein und vergeben Sie Rollen. Auch die Datenregion jeder Website (EU oder US) wird hier gewählt.',
	'tour.done.title': 'Warten auf das erste Ereignis?',
	'tour.done.body':
		'Die Installationsseite zeigt das SDK-Snippet, Ihren Site-Key und ob sich das SDK gemeldet hat. Die Doku deckt jedes Framework ab.',
	'tour.done.install': 'Installation öffnen',
	'tour.done.docs': 'Doku lesen'
};
